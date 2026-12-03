// StockIA — interfaz DEMO (Bloque 38). Solo usa textContent: nunca inserta HTML recibido.
"use strict";

const ETIQUETAS = {
  respondida: "Respondida",
  abstencion: "Abstención: el servicio no identificó un único producto y no informa cantidad",
  error_validacion: "Petición inválida",
  error_interno: "Error interno de la API",
};

function fila(lista, termino, valor) {
  const dt = document.createElement("dt");
  dt.textContent = termino;
  const dd = document.createElement("dd");
  dd.textContent = valor;
  lista.append(dt, dd);
}

function mostrar(http, datos) {
  const seccion = document.getElementById("resultado");
  const estado = document.getElementById("estado");
  const detalle = document.getElementById("detalle");
  const respuesta = document.getElementById("respuesta");
  detalle.replaceChildren();
  respuesta.textContent = "";
  seccion.hidden = false;
  seccion.dataset.http = String(http);

  if (datos && typeof datos.estado === "string") {
    seccion.dataset.estado = datos.estado;
    estado.textContent = ETIQUETAS[datos.estado] || datos.estado;
    if (http !== 200) estado.textContent = `Error HTTP ${http} · ${estado.textContent}`;
    if (datos.producto) fila(detalle, "Producto", `${datos.producto.sku} · ${datos.producto.nombre}`);
    if (datos.cantidad !== null && datos.cantidad !== undefined) fila(detalle, "Cantidad", String(datos.cantidad));
    if (datos.fuente) fila(detalle, "Fuente", datos.fuente);
    if (datos.trace_id) fila(detalle, "trace_id", datos.trace_id);
    respuesta.textContent = datos.respuesta || datos.mensaje || "";
    return;
  }
  // Errores sin el contrato de consulta (interfaz, 404/405 de la API o API no disponible).
  seccion.dataset.estado = "error";
  estado.textContent = `Error HTTP ${http}`;
  respuesta.textContent = (datos && datos.mensaje) || "No se pudo completar la consulta.";
}

async function consultar(evento) {
  evento.preventDefault();
  const boton = document.getElementById("enviar");
  const pregunta = document.getElementById("pregunta").value;
  boton.disabled = true;
  try {
    const r = await fetch("/api/consulta", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pregunta }),
    });
    let datos = null;
    try { datos = await r.json(); } catch (_) { datos = null; }
    mostrar(r.status, datos);
  } catch (_) {
    mostrar(0, { mensaje: "No se pudo contactar con la interfaz." });
  } finally {
    boton.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("formulario").addEventListener("submit", consultar);
});
