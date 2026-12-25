/* global Sha1 */
/**
 * Pantalla de inicio de la caja: "Volver al menú" en vez de "Backend".
 * La caja está abierta con la sesión del dueño, así que para salir al menú se pide el PIN del dueño
 * directamente (antes salía la lista de cajeros y había que buscarse).
 */
import { LoginScreen } from "@point_of_sale/app/screens/login_screen/login_screen";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";

patch(LoginScreen.prototype, {
    setup() {
        super.setup(...arguments);
        this.dialogoTienda = useService("dialog");
    },
    get backBtnName() {
        if (this.pos.config.module_pos_hr && !this.pos.login) {
            return "Volver al menú";
        }
        return super.backBtnName;
    },
    async clickBack() {
        if (!this.pos.config.module_pos_hr || this.pos.login) {
            return super.clickBack(...arguments);
        }
        const dueno = this.pos.models["hr.employee"].find(
            (e) => e.user_id && e.user_id.id === this.pos.user.id
        );
        if (!dueno) {
            return super.clickBack(...arguments);
        }
        if (dueno._pin) {
            const pin = await makeAwaitable(this.dialogoTienda, NumberPopup, {
                formatDisplayedValue: (x) => x.replace(/./g, "•"),
                title: `PIN de ${dueno.name} para volver al menú`,
            });
            if (!pin) {
                return;
            }
            if (dueno._pin !== Sha1.hash(pin)) {
                this.pos.notification.add("Ese no es el PIN del dueño.", { type: "danger", title: "PIN incorrecto" });
                return;
            }
        }
        this.pos.closePos();
    },
});
