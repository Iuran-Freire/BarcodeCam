// ================= Helpers =================
function setActionMsg(txt) {
  const el = document.getElementById("action-msg");
  if (el) {
    el.textContent = txt;
    setTimeout(() => { el.textContent = ""; }, 2500);
  }
}

function renderLast(rows) {
  const tb = document.querySelector("#last-table tbody");
  if (!tb) return;
  tb.innerHTML = "";
  rows.forEach(r => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${r.id}</td>
      <td>${r.sn ?? ""}</td>
      <td>${r.mac ?? ""}</td>
    `;
    tb.appendChild(tr);
  });
}

// ================= Polling =================
function pollStatus() {
  fetch("/api/status")
    .then(r => r.json())
    .then(j => {
      const elSN = document.getElementById("sn");
      const elMAC = document.getElementById("mac");
      const elStatus = document.getElementById("status");
      if (elSN) elSN.textContent = j.sn || "—";
      if (elMAC) elMAC.textContent = j.mac || "—";
      if (elStatus) elStatus.textContent = "Status: " + (j.status || "—");
    })
    .catch(() => { });
}

function pollLast() {
  fetch("/api/last")
    .then(r => r.json())
    .then(renderLast)
    .catch(() => { });
}

// primeiros polls e timers
pollStatus();
pollLast();
setInterval(pollStatus, 400);
setInterval(pollLast, 1500);

// ================= Botões =================

// Limpar leitura atual (zera buffers + HUD no servidor)
document.getElementById("btn-clear-current")?.addEventListener("click", () => {
  fetch("/limpar_banco", { method: "POST" })
    .then(r => r.json())
    .then(j => {
      document.getElementById("sn").textContent = "—";
      document.getElementById("mac").textContent = "—";
      setActionMsg(j.msg || "Leitura atual limpa");
    })
    .catch(err => setActionMsg("Erro ao limpar leitura atual: " + err));
});

// Apagar último registro do banco
document.getElementById("btn-delete-last")?.addEventListener("click", () => {
  if (!confirm("Apagar o último registro do banco?")) return;
  fetch("/api/delete_last", { method: "POST" })
    .then(r => r.json())
    .then(j => {
      if (j.ok) {
        setActionMsg("Último registro apagado (ID " + j.last_id + ")");
      } else {
        setActionMsg(j.msg || "Banco já está vazio.");
      }
      pollLast();
    })
    .catch(err => setActionMsg("Erro: " + err));
});

// Apagar todos os registros do banco
document.getElementById("btn-delete-all")?.addEventListener("click", () => {
  if (!confirm("Tem certeza que deseja apagar TODOS os registros?")) return;
  fetch("/api/delete_all", { method: "POST" })
    .then(r => r.json())
    .then(() => { setActionMsg("Todos os registros apagados"); pollLast(); })
    .catch(err => setActionMsg("Erro: " + err));
});

// Exportar Excel
document.getElementById("btn-export")?.addEventListener("click", () => {
  window.open("/export", "_blank");
});

// Encerrar servidor (para a thread da câmera e fecha o processo)
document.getElementById("btn-shutdown")?.addEventListener("click", () => {
  if (!confirm("Encerrar o servidor agora?")) return;
  fetch("/shutdown", { method: "POST" })
    .then(res => res.text())
    .then(msg => { alert(msg); })
    .catch(err => alert("Erro: " + err));
});
