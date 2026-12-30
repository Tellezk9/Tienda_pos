/**
 * Al escoger un cliente que es empresa (por ejemplo, el mismo negocio), el POS marcaba "Factura" solo y
 * entonces exigía cliente para cobrar. Mientras la tienda factura por fuera, la casilla queda como estaba.
 */
import { patch } from "@web/core/utils/patch";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

patch(PosOrder.prototype, {
    setPartner(partner) {
        const antes = this.isToInvoice();
        super.setPartner(partner);
        if (!antes && partner?.is_company) {
            this.setToInvoice(false);
        }
    },
});
