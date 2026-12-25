/**
 * Pantalla de progreso de una actualización. Pregunta cada 2 segundos en qué va; mientras el programa
 * se reinicia no hay respuesta, y eso también se muestra.
 */
import { Component, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";

const PORCENTAJE = { buscando: 8, actualizando: 50, actualizado: 100, al_dia: 100 };
const FIN = ["actualizado", "al_dia", "error", "instalador", "sin_conexion"];

export class ActualizandoTienda extends Component {
    static template = "roles_tienda.Actualizando";
    static props = ["*"];

    setup() {
        this.inicio = Date.now();
        this.versionInicial = null;
        this.s = useState({
            producto: "", mensaje: "Buscando una versión nueva...", porcentaje: 3,
            fin: false, tipo: "progreso", reiniciando: false,
        });
        this.revisar();
        this.timer = setInterval(() => this.revisar(), 2000);
        onWillUnmount(() => clearInterval(this.timer));
    }

    async revisar() {
        if (this.s.fin) {
            return;
        }
        let d;
        try {
            const r = await fetch("/tienda/actualizacion/estado", { cache: "no-store", credentials: "same-origin" });
            if (!r.ok) {
                throw new Error(String(r.status));
            }
            d = await r.json();
        } catch {
            // El programa se está reiniciando con la versión nueva
            this.s.reiniciando = true;
            this.s.mensaje = "Reiniciando el programa con la versión nueva...";
            this.s.porcentaje = Math.max(this.s.porcentaje, 75);
            return;
        }
        this.s.producto = d.producto || "";
        if (this.versionInicial === null) {
            this.versionInicial = d.version_instalada;
        }
        const segundos = (Date.now() - this.inicio) / 1000;
        let estado = d.estado;
        // Si el programa volvió con otra versión, ya terminó aunque el estado aún no lo diga
        if (this.s.reiniciando && d.version_instalada && d.version_instalada !== this.versionInicial && !FIN.includes(estado)) {
            estado = "actualizado";
            d.mensaje = `Versión ${d.version_instalada} instalada.`;
        }
        if (estado === "al_dia" && segundos < 5) {
            return; // el actualizador aún no ha empezado a escribir
        }
        if (segundos > 900 && !FIN.includes(estado)) {
            estado = "error";
            d.mensaje = "Está tardando demasiado. Revisa más tarde en Configuración > Buscar actualizaciones.";
        }
        this.s.mensaje = d.mensaje || this.s.mensaje;
        this.s.porcentaje = Math.max(this.s.porcentaje, d.porcentaje || PORCENTAJE[estado] || this.s.porcentaje);
        if (FIN.includes(estado)) {
            this.s.fin = true;
            this.s.porcentaje = 100;
            this.s.tipo = ["actualizado", "al_dia"].includes(estado) ? "bien" : "mal";
            if (estado === "al_dia") {
                this.s.mensaje = d.mensaje || "Todo está al día.";
            }
            clearInterval(this.timer);
        }
    }

    volver() {
        // Recarga completa: así se ven de una vez los cambios de la versión nueva
        window.location.href = "/odoo";
    }
}

registry.category("actions").add("tienda_actualizando", ActualizandoTienda);
