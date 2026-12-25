/** Quita del menú del usuario los enlaces a la ayuda y la cuenta del motor. */
import { registry } from "@web/core/registry";

const items = registry.category("user_menuitems");
for (const key of ["support", "odoo_account", "documentation"]) {
    if (items.contains(key)) {
        items.remove(key);
    }
}
