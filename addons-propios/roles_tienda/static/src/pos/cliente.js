import { patch } from "@web/core/utils/patch";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

// Tienda Pos no usa la factura interna del motor: la facturación electrónica
// sale por su propio módulo (Siigo) con cada venta pagada. Marcar "Factura"
// solo exigía cliente y fallaba al crear el PDF, así que nunca se marca.
patch(PosOrder.prototype, {
    setToInvoice(toInvoice) {
        super.setToInvoice(false);
    },
});
