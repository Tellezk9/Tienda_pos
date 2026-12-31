import { Component, onWillDestroy, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";

const CADA = 60000;

// Aviso rojo en la barra de arriba cuando la tienda online lleva rato sin sincronizar.
export class AvisoTiendaOnline extends Component {
    static template = "tienda_online.Aviso";
    static props = {};
    setup() {
        this.action = useService("action");
        this.state = useState({ tiendas: [] });
        onWillStart(() => {
            this.revisar();
        });
        const reloj = setInterval(() => this.revisar(), CADA);
        onWillDestroy(() => clearInterval(reloj));
    }
    async revisar() {
        try {
            this.state.tiendas = await rpc(
                "/web/dataset/call_kw/shop.store/aviso_sin_sincronizar",
                { model: "shop.store", method: "aviso_sin_sincronizar", args: [], kwargs: {} },
                { silent: true }
            );
        } catch {
            // sin permiso o sin conexión con el programa: no se muestra nada
        }
    }
    get detalle() {
        return this.state.tiendas.map((t) => `${t.nombre}: desde ${t.desde}. ${t.motivo}`).join("\n");
    }
    abrir() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "shop.store",
            res_id: this.state.tiendas[0].id,
            views: [[false, "form"]],
        });
    }
}

registry.category("systray").add("tienda_online.aviso", { Component: AvisoTiendaOnline }, { sequence: 200 });
