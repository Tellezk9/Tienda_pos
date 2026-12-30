import { patch } from "@web/core/utils/patch";
import { PosConfig } from "@point_of_sale/app/models/pos_config";

// Las impresoras térmicas solo hacen negro: el recibo usa el logo de la
// empresa pasado a negro sólido (el programa lo prepara), así no sale en
// puntitos. Sirve para cualquier logo, de cualquier color.
patch(PosConfig.prototype, {
    get receiptCompanyLogoUrl() {
        const empresa = this.company_id;
        const version = (empresa.write_date || "").replace(/\D/g, "");
        return `/tienda/logo_recibo/${empresa.id}?v=${version}`;
    },
});
