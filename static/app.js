const form = document.getElementById("form-inscripcion");
const nombreInput = document.getElementById("nombre");
const rutInput = document.getElementById("rut");
const areaInput = document.getElementById("area");
const btnAnotarme = document.getElementById("btn-anotarme");
const errorMsg = document.getElementById("error-msg");
const okMsg = document.getElementById("ok-msg");
const mensajeCerrado = document.getElementById("mensaje-cerrado");
const tbody = document.getElementById("tbody-pasajeros");
const listaVacia = document.getElementById("lista-vacia");

function mostrarError(texto) {
  errorMsg.textContent = texto;
  errorMsg.classList.remove("oculto");
  okMsg.classList.add("oculto");
}

function mostrarOk(texto) {
  okMsg.textContent = texto;
  okMsg.classList.remove("oculto");
  errorMsg.classList.add("oculto");
}

function limpiarMensajes() {
  errorMsg.classList.add("oculto");
  okMsg.classList.add("oculto");
}

async function cargarEstado() {
  const res = await fetch("/api/estado");
  const data = await res.json();

  document.getElementById("fecha-viaje").textContent = data.fechaViaje;
  document.getElementById("cupos-disponibles").textContent = data.cuposDisponibles;
  document.getElementById("cupo-total").textContent = data.cupoTotal;
  document.getElementById("hora-cierre").textContent = data.horaCierre;

  const cerrado = data.cerrado;
  mensajeCerrado.classList.toggle("oculto", !cerrado);
  btnAnotarme.disabled = cerrado || data.cuposDisponibles <= 0;

  tbody.innerHTML = "";
  if (data.pasajeros.length === 0) {
    listaVacia.classList.remove("oculto");
  } else {
    listaVacia.classList.add("oculto");
    data.pasajeros.forEach((p, i) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${i + 1}</td>
        <td>${escapeHtml(p.nombre)}</td>
        <td>${escapeHtml(p.rut || "")}</td>
        <td>${escapeHtml(p.area || "")}</td>
        <td><button class="cancelar" data-id="${p.id}">Cancelar</button></td>
      `;
      tbody.appendChild(tr);
    });
  }
}

function escapeHtml(texto) {
  const div = document.createElement("div");
  div.textContent = texto;
  return div.innerHTML;
}

function rutValido(rut) {
  const limpio = rut.toUpperCase().replace(/\./g, "").replace(/\s/g, "");
  const match = limpio.match(/^(\d{1,8})-([\dK])$/);
  if (!match) return false;

  const cuerpo = match[1];
  const dv = match[2];
  let suma = 0;
  let multiplo = 2;
  for (let i = cuerpo.length - 1; i >= 0; i--) {
    suma += parseInt(cuerpo[i], 10) * multiplo;
    multiplo = multiplo < 7 ? multiplo + 1 : 2;
  }
  const resto = 11 - (suma % 11);
  const dvEsperado = resto === 11 ? "0" : resto === 10 ? "K" : String(resto);
  return dv === dvEsperado;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  limpiarMensajes();

  const nombre = nombreInput.value.trim();
  const rut = rutInput.value.trim();
  const area = areaInput.value.trim();

  if (!rutValido(rut)) {
    mostrarError("El RUT ingresado no es válido. Formato: 12.345.678-9");
    return;
  }

  if (!area) {
    mostrarError("Selecciona un área");
    return;
  }

  const res = await fetch("/api/inscribir", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nombre, rut, area }),
  });
  const data = await res.json();

  if (!res.ok) {
    mostrarError(data.error || "No se pudo completar la inscripción");
    return;
  }

  form.reset();
  mostrarOk("¡Listo! Quedaste anotado/a para el viaje de mañana.");
  cargarEstado();
});

tbody.addEventListener("click", async (e) => {
  if (!e.target.classList.contains("cancelar")) return;
  const id = e.target.dataset.id;
  limpiarMensajes();

  const res = await fetch(`/api/inscribir/${id}`, { method: "DELETE" });
  const data = await res.json();

  if (!res.ok) {
    mostrarError(data.error || "No se pudo cancelar la inscripción");
    return;
  }
  cargarEstado();
});

cargarEstado();
setInterval(cargarEstado, 20000);
