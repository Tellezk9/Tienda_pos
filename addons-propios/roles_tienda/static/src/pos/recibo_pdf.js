import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { useTrackedAsync } from "@point_of_sale/app/hooks/hooks";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";

// Guardar el recibo en PDF: lo arma el programa (sin internet también) y el
// navegador lo deja en la carpeta de descargas.
patch(PosStore.prototype, {
    async guardarReciboPdf(order) {
        const fallo = (motivo) =>
            this.notification.add(motivo, { type: "danger", title: _t("No se pudo guardar el PDF") });
        if (!order?.isSynced) {
            fallo(_t("Esta venta todavía no se ha guardado. Espera un momento e intenta otra vez."));
            return;
        }
        try {
            const res = await fetch(`/report/pdf/roles_tienda.recibo_venta/${order.id}`);
            if (!res.ok || !(res.headers.get("Content-Type") || "").includes("pdf")) {
                throw new Error(`respuesta ${res.status}`);
            }
            const url = URL.createObjectURL(await res.blob());
            const enlace = document.createElement("a");
            enlace.href = url;
            const numero = (order.pos_reference || order.name || String(order.id)).replace(/[^\w-]+/g, " ").trim();
            enlace.download = `Recibo ${numero}.pdf`;
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(() => URL.revokeObjectURL(url), 10000);
        } catch (e) {
            console.warn("Recibo en PDF:", e);
            fallo(_t("Intenta otra vez. Si sigue, imprime el recibo y avísale al dueño."));
        }
    },
});

patch(ReceiptScreen.prototype, {
    setup() {
        super.setup(...arguments);
        this.guardarPdf = useTrackedAsync(() => this.pos.guardarReciboPdf(this.currentOrder));
    },
});

patch(TicketScreen.prototype, {
    setup() {
        super.setup(...arguments);
        this.guardarPdf = useTrackedAsync((order) => this.pos.guardarReciboPdf(order));
    },
});
