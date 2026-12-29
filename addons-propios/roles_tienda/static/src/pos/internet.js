/** Aviso permanente en la barra de la caja: con internet o sin internet. */
import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";

const CADA = 20000;

export class EstadoInternet extends Component {
    static template = "roles_tienda.EstadoInternet";
    static props = {};

    setup() {
        // null = todavía no se sabe; true / false = resultado de la última revisión
        this.state = useState({ internet: navigator.onLine ? null : false });
        this.revisar = this.revisar.bind(this);
        onMounted(() => {
            this.revisar();
            this.reloj = setInterval(this.revisar, CADA);
            window.addEventListener("online", this.revisar);
            window.addEventListener("offline", this.revisar);
        });
        onWillUnmount(() => {
            clearInterval(this.reloj);
            window.removeEventListener("online", this.revisar);
            window.removeEventListener("offline", this.revisar);
        });
    }

    async revisar() {
        if (!navigator.onLine) {
            this.state.internet = false;
            return;
        }
        try {
            const r = await fetch("/tienda/internet", { cache: "no-store", credentials: "same-origin" });
            if (r.ok) {
                this.state.internet = Boolean((await r.json()).internet);
            }
        } catch {
            // El programa no respondió: la caja ya muestra su propio aviso de conexión.
        }
    }

    get titulo() {
        if (this.state.internet === false) {
            return "Sin internet. Puedes seguir vendiendo; la tienda online y las actualizaciones se ponen al día cuando vuelva.";
        }
        return this.state.internet ? "Con internet" : "Revisando internet...";
    }
}

patch(Navbar, { components: { ...Navbar.components, EstadoInternet } });
