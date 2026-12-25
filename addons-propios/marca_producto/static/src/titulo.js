/** Cambia el nombre del motor por el nombre del producto en el título de la pestaña, en cualquier pantalla. */
import { PRODUCTO } from "./producto_datos";

const NOMBRE = PRODUCTO.nombre;
function corregir() {
    const t = document.title;
    if (t && /\bOdoo\b/.test(t)) {
        document.title = t.replace(/\bOdoo\b/g, NOMBRE);
    }
}
corregir();
const head = document.head || document.documentElement;
new MutationObserver(corregir).observe(head, { subtree: true, childList: true, characterData: true });
