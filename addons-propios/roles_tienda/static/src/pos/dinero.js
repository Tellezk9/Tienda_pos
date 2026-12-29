/**
 * Cifras de plata en la caja (apertura, cierre, entradas y salidas de efectivo):
 * - pone solos los puntos de miles mientras se escribe (150000 -> 150.000);
 * - los centavos van después de la coma y no se ponen solos: si no hay, se avisa "sin centavos";
 * - si el efectivo queda en 0 al abrir o cerrar, pregunta antes de seguir.
 */
import { patch } from "@web/core/utils/patch";
import { localization } from "@web/core/l10n/localization";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Input } from "@point_of_sale/app/components/inputs/input/input";
import { OpeningControlPopup } from "@point_of_sale/app/components/popups/opening_control_popup/opening_control_popup";
import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";

function escapar(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function formatearDinero(texto) {
    const miles = localization.thousandsSep || ".";
    const coma = localization.decimalPoint || ",";
    let t = String(texto ?? "").replace(new RegExp(`[^0-9${escapar(coma)}-]`, "g"), "");
    const negativo = t.startsWith("-");
    t = t.replace(/-/g, "");
    const i = t.indexOf(coma);
    let entero = i >= 0 ? t.slice(0, i) : t;
    const centavos = i >= 0 ? t.slice(i + 1).replaceAll(coma, "").slice(0, 2) : null;
    entero = entero.replace(/^0+(?=\d)/, "");
    if (!entero && centavos !== null) {
        entero = "0";
    }
    entero = entero.replace(/\B(?=(\d{3})+(?!\d))/g, miles);
    return (negativo ? "-" : "") + entero + (centavos !== null ? coma + centavos : "");
}

// Para dejar el cursor en su sitio se cuentan los dígitos y la coma de los centavos (los puntos los pone el sistema).
function cuenta(c) {
    return /[0-9-]/.test(c) || c === (localization.decimalPoint || ",");
}
function contar(texto) {
    return [...texto].filter(cuenta).length;
}

Input.props = { ...Input.props, dinero: { type: Boolean, optional: true } };

patch(Input.prototype, {
    setValue(newValue, tModel) {
        if (!this.props.dinero || typeof newValue !== "string") {
            return super.setValue(newValue, tModel);
        }
        const formateado = formatearDinero(newValue);
        // Dejar el cursor después del mismo número de dígitos en que estaba.
        const el = document.activeElement;
        let digitos = null;
        if (el && el.tagName === "INPUT" && el.value === newValue && el.selectionStart !== null) {
            digitos = contar(newValue.slice(0, el.selectionStart));
        }
        super.setValue(formateado, tModel);
        if (digitos !== null) {
            requestAnimationFrame(() =>
                requestAnimationFrame(() => {
                    if (document.activeElement !== el) {
                        return;
                    }
                    let pos = 0;
                    let vistos = 0;
                    while (pos < el.value.length && vistos < digitos) {
                        if (cuenta(el.value[pos])) {
                            vistos++;
                        }
                        pos++;
                    }
                    el.setSelectionRange(pos, pos);
                })
            );
        }
    },
    get sinCentavos() {
        const v = this.getValue();
        return Boolean(this.props.dinero && v && !String(v).includes(localization.decimalPoint || ","));
    },
});

function preguntarCero(componente, que, seguir) {
    componente.dialog.add(ConfirmationDialog, {
        title: "El efectivo está en 0",
        body: `No hay efectivo en ${que}. ¿Es correcto, o falta contarlo?`,
        confirmLabel: "Sí, seguir con 0",
        cancelLabel: "Contar el efectivo",
        confirm: seguir,
        cancel: () => {},
    });
}

patch(OpeningControlPopup.prototype, {
    async confirm() {
        if (this.cashMethodCount && !this._ceroAceptado) {
            const valor = this.env.utils.isValidFloat(this.state.openingCash)
                ? this.env.utils.parseValidFloat(this.state.openingCash)
                : null;
            if (valor === 0) {
                preguntarCero(this, "la apertura", () => {
                    this._ceroAceptado = true;
                    return this.confirm();
                });
                return;
            }
        }
        return super.confirm(...arguments);
    },
});

patch(ClosePosPopup.prototype, {
    async confirm() {
        const id = this.props.default_cash_details?.id;
        if (this.pos.config.cash_control && id && !this._ceroAceptado) {
            const contado = this.state.payments[id]?.counted;
            if (this.env.utils.isValidFloat(contado) && this.env.utils.parseValidFloat(contado) === 0) {
                preguntarCero(this, "el conteo del cierre", () => {
                    this._ceroAceptado = true;
                    return this.confirm();
                });
                return;
            }
        }
        return super.confirm(...arguments);
    },
});
