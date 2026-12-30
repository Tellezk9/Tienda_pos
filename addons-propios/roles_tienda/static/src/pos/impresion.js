import { patch } from "@web/core/utils/patch";
import { PrinterService } from "@point_of_sale/app/services/printer_service";
import { waitImages } from "@point_of_sale/utils";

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
