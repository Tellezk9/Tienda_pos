import { patch } from "@web/core/utils/patch";
import { PrinterService } from "@point_of_sale/app/services/printer_service";
import { waitImages } from "@point_of_sale/utils";
import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { BasePrinter } from "@point_of_sale/app/utils/printer/base_printer";
import { PosPrinterService } from "@point_of_sale/app/services/pos_printer_service";

// Impresoras térmicas de rollo (80 mm): el controlador de Windows suele traer
// una hoja larguísima, y el navegador imprime el recibo en esa hoja entera.
// Antes de imprimir medimos el recibo y le decimos al navegador que la hoja
// mide exactamente eso, así la impresora corta donde termina el recibo.
const PX_A_MM = 25.4 / 96;

export function altoReciboMm(el) {
    document.body.classList.add("tp-midiendo-recibo");
    try {
        const alto = el.getBoundingClientRect().height;
        // 10 px de margen arriba (lo pone el motor) + 30 px de aire al final.
        return Math.ceil((alto + 40) * PX_A_MM);
    } finally {
        document.body.classList.remove("tp-midiendo-recibo");
    }
}

patch(PrinterService.prototype, {
    printWeb(el) {
        this.renderer.whenMounted({
            el,
            callback: async (el) => {
                await waitImages(el);
                const hoja = document.createElement("style");
                hoja.textContent = `@page { size: 80mm ${altoReciboMm(el)}mm; margin: 0; }`;
                document.head.appendChild(hoja);
                try {
                    window.print(el);
                } finally {
                    hoja.remove();
                }
            },
        });
        return true;
    },
});

// ---------------------------------------------------------------------------
// Impresión directa: la caja convierte el recibo en imagen y el servidor de
// este mismo computador se lo manda a la impresora en su idioma (ESC/POS).
// Así no pasa por la ventana de imprimir del navegador ni por el controlador.

export class ImpresoraTienda extends BasePrinter {
    async sendPrintingJob(imagen) {
        const res = await rpc("/tienda/imprimir", { imagen });
        this.ultimoError = res?.error;
        return res;
    }
    openCashbox() {
        return rpc("/tienda/cajon", {});
    }
    getActionError() {
        return {
            successful: false,
            canRetry: true,
            message: {
                title: _t("No se pudo imprimir"),
                body: _t("No hubo respuesta del programa. Intenta otra vez."),
            },
        };
    }
    getResultsError() {
        return {
            successful: false,
            canRetry: true,
            message: {
                title: _t("No se pudo imprimir"),
                body: (this.ultimoError || "") + " " +
                    _t("Revisa que la impresora esté prendida y conectada, o imprime con el navegador."),
            },
        };
    }
}

const LOCAL = ["localhost", "127.0.0.1", "[::1]"];

patch(PosPrinterService.prototype, {
    setup() {
        super.setup(...arguments);
        this.impresoraTienda = null;
        if (LOCAL.includes(window.location.hostname)) {
            rpc("/tienda/impresora/estado", {}, { silent: true })
                .then((r) => {
                    if (r?.directa) {
                        this.impresoraTienda = new ImpresoraTienda();
                        // El informe de ventas del cierre también sale por la impresora de recibos.
                        if (this.hardware_proxy && !this.hardware_proxy.printer) {
                            this.hardware_proxy.printer = this.impresoraTienda;
                        }
                    }
                })
                .catch(() => {});
        }
    },
    setPrinter(dispositivo) {
        super.setPrinter(dispositivo || this.impresoraTienda);
    },
});
