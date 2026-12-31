import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";

// Cuando la tienda online cambia un precio o trae un producto nuevo, la caja abierta lo recibe al instante.
patch(PosStore.prototype, {
    async setup() {
        await super.setup(...arguments);
        this.data.connectWebSocket("TIENDA_PRODUCTOS", async ({ ids }) => {
            try {
                await this.data.callRelated(
                    "product.template",
                    "load_product_from_pos",
                    [odoo.pos_config_id, [["id", "in", ids]], 0, 0],
                    {},
                    false
                );
            } catch (e) {
                console.warn("No se pudieron traer los productos nuevos", e);
            }
        });
    },
});
