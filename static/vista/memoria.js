/* memoria.js — Tu puesto queda como lo dejaste (vista de pasajero, lo pidió el usuario el 2026-12-24): entrar y salir de la
   vista mil veces no puede cambiar nada. Se guarda por vuelo y por silla, y solo el último vuelo. Lógica pura: `almacen`
   es localStorage o algo igual; si no deja guardar, la vista sigue sin memoria. */
(function (raiz) {
'use strict';
const LLAVE = 'vista-puesto';
function crear(almacen, vuelo) {
  let todo = null; try { todo = JSON.parse(almacen.getItem(LLAVE)); } catch (e) { /* sin memoria */ }
  if (!todo || todo.vuelo !== vuelo || typeof todo.sillas !== 'object' || !todo.sillas) todo = { vuelo, sillas: {} };
  let ult = JSON.stringify(todo);
  return { leer: silla => todo.sillas[silla] || {}, quien: () => todo.vuelo,
    // Devuelve si de verdad escribió algo: se llama cada segundo y casi nunca hay nada nuevo
    guardar(silla, datos) { todo.sillas[silla] = datos; const s = JSON.stringify(todo); if (s === ult) return false; ult = s; try { almacen.setItem(LLAVE, s); } catch (e) { return false; } return true; } };
}
const API = { crear, LLAVE };
raiz.Memoria = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
