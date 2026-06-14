// ============================================================
// Cliente Web - Interface do Sistema de Parques
// ============================================================

console.log("Cliente Web iniciado.");

// Parque atualmente selecionado pelo utilizador
let parqueSelecionado = null;


// ------------------------------------------------------------
// Função auxiliar: verifica se o parque selecionado é o nosso
// (usado para ativar funcionalidades exclusivas)
// ------------------------------------------------------------
function isMeuParque(parque) {
    return parque.ip === "10.8.0.212" && parque.porta === 5000;
}


// ------------------------------------------------------------
// Obter lista de parques através do backend Flask
// (o Flask comunica com o Gestor)
// ------------------------------------------------------------
async function carregarParques() {
    const url = "/api/parques"; // endpoint local do cliente web

    try {
        const resp = await fetch(url);
        if (!resp.ok) throw new Error();

        const lista = await resp.json();
        mostrarListaParques(lista);

    } catch {
        document.getElementById("parques").innerHTML =
            `<li style="color:red;">Não foi possível contactar o Gestor.</li>`;
    }
}


// ------------------------------------------------------------
// Apresentar a lista de parques no HTML
// ------------------------------------------------------------
function mostrarListaParques(lista) {
    const ul = document.getElementById("parques");
    ul.innerHTML = "";

    lista.forEach(parque => {
        const li = document.createElement("li");
        li.textContent = `${parque.nome} — ${parque.ip}:${parque.porta}`;

        li.onclick = () => {
            parqueSelecionado = parque;

            // Mostrar área de informação
            document.getElementById("barraContainer").style.display = "block";
            document.getElementById("infoParque").innerHTML =
                `<p>A carregar informação de <strong>${parque.nome}</strong>...</p>`;

            atualizarExtras();

            // Pedido seguro de informação do parque
            carregarInfoSegura(parque);

            // Funcionalidades adicionais apenas para o nosso parque
            if (isMeuParque(parque)) {
                carregarEstado();
                carregarOcupacao();
            }
        };

        ul.appendChild(li);
    });
}

 
// ------------------------------------------------------------
// Pedido de informação segura do parque (via Flask)
// ------------------------------------------------------------
async function carregarInfoSegura(parque) {
    try {
        // O pedido é feito ao cliente web.
        // O Flask valida o certificado e a assinatura do parque.
        const resp = await fetch(
            `/api/parque/secure/info?ip=${parque.ip}&porta=${parque.porta}`
        );

        if (!resp.ok) {
            throw new Error("Erro ao validar informações seguras");
        }

        const dados = await resp.json();

        console.log("[INFO] ✅ Dados validados pelo Flask!");
        mostrarInfoParque(dados, parque.nome);

    } catch (erro) {
        console.error("[INFO] ❌ Erro:", erro);
        document.getElementById("infoParque").innerHTML =
            `<p style="color:red;">⚠️ Erro ao validar dados de ${parque.nome}</p>`;
    }
}


// ------------------------------------------------------------
// Atualizar cartão de detalhes do parque selecionado
// ------------------------------------------------------------
function mostrarInfoParque(info, nomeParque) {
    const barra = document.getElementById("barraOcupacao");

    // Compatibilidade: alguns parques usam "lotação", outros "lotacao"
    const lotacao = info["lotação"] || info["lotacao"];

    // Atualizar barra de ocupação
    if (lotacao && info.livre != null) {
        const percent =
            Math.round(((lotacao - info.livre) / lotacao) * 100);

        barra.style.width = percent + "%";

        // Cor da barra consoante o nível de ocupação
        barra.style.background =
            percent < 50 ? "linear-gradient(90deg,#22c55e,#4ade80)" :
            percent < 80 ? "linear-gradient(90deg,#facc15,#fde047)" :
                           "linear-gradient(90deg,#ef4444,#f87171)";
    }

    // Atualizar informação textual
    document.getElementById("infoParque").innerHTML = `
        <h3>${nomeParque}</h3>
        <p><strong>Lotação:</strong> ${lotacao ?? "N/D"}</p>
        <p><strong>Lugares livres:</strong> ${info.livre ?? "N/D"}</p>
        <p><strong>Tarifa base:</strong> ${info.tarifa_base ?? "N/D"} €</p>
        <p><strong>Tarifa/h:</strong> ${info["tarifa/h"] ?? "N/D"} €</p>
        <p><strong>Tarifa máxima:</strong> ${info.tarifa_max ?? "N/D"} €</p>
    `;
}


// ------------------------------------------------------------
// Pedido seguro de cálculo de custo (via Flask)
// ------------------------------------------------------------
async function calcularCusto() {
    if (!parqueSelecionado) {
        alert("Seleciona um parque primeiro");
        return;
    }

    const m = Number(document.getElementById("tempo").value);
    if (!m || m <= 0) {
        alert("Insere um número de minutos válido.");
        return;
    }

    try {
        // Pedido seguro ao cliente web
        const resp = await fetch(
            `/api/parque/secure/custo?ip=${parqueSelecionado.ip}&porta=${parqueSelecionado.porta}&tempo=${m}`
        );

        if (!resp.ok) {
            throw new Error("Erro ao validar custo");
        }

        const dados = await resp.json();

        console.log("[CUSTO] ✅ Custo validado pelo Flask!");

        document.getElementById("custoResultadoBox").style.display = "block";
        document.getElementById("custoResultadoValor").textContent =
            `${dados.valor.toFixed(2)} €`;

    } catch (erro) {
        console.error("[CUSTO] ❌ Erro:", erro);
        document.getElementById("custoResultadoBox").style.display = "block";
        document.getElementById("custoResultadoValor").textContent =
            "Erro na validação";
    }
}

 
// ------------------------------------------------------------
// Estado individual de cada lugar (apenas para o nosso parque)
// ------------------------------------------------------------
async function carregarEstado() {
    try {
        // Pedido direto ao endpoint /estado do parque
        const resp = await fetch(
            `http://${parqueSelecionado.ip}:${parqueSelecionado.porta}/estado`
        );
        const dados = await resp.json();

        // Construção dinâmica dos cartões de estado
        const html = Object.entries(dados)
            .map(([id, estado]) =>
                `<div class="estado-card ${
                    estado === "LIVRE" ? "estado-livre" : "estado-ocupado"
                }">
                    <div class="estado-numero">Lugar ${id}</div>
                    <div class="estado-label">${estado}</div>
                 </div>`
            )
            .join("");

        document.getElementById("resultadoEstado").innerHTML = html;

    } catch {
        document.getElementById("resultadoEstado").textContent =
            "Erro ao carregar estado.";
    }
}


// ------------------------------------------------------------
// Ocupação global do parque (apenas para o nosso parque)
// ------------------------------------------------------------
async function carregarOcupacao() {
    try {
        // Pedido direto ao endpoint /ocupacao do parque
        const resp = await fetch(
            `http://${parqueSelecionado.ip}:${parqueSelecionado.porta}/ocupacao`
        );
        const dados = await resp.json();

        // Valores base (com fallback)
        const ocupacao = Math.round(dados.ocupacao ?? 0);
        const ocupados = dados.ocupados ?? 0;
        const livres   = dados.livres   ?? 0;
        const total    = dados.total    ?? (ocupados + livres || 1);

        // ----------------------------------------------------
        // Indicador circular de ocupação
        // ----------------------------------------------------
        const circle = document.getElementById("ocupacaoCircle");
        const percentText = document.getElementById("ocupacaoPercentText");

        if (circle && percentText) {
            const cor =
                ocupacao < 50 ? "#22c55e" :
                ocupacao < 80 ? "#facc15" :
                                "#ef4444";

            circle.style.background =
                `conic-gradient(
                    ${cor} 0% ${ocupacao}%,
                    rgba(255,255,255,0.08) ${ocupacao}% 100%
                )`;

            percentText.textContent = `${ocupacao}%`;
        }

        // ----------------------------------------------------
        // Gráfico de barras (ocupados / livres)
        // ----------------------------------------------------
        const barraOcupados = document.getElementById("barraOcupados");
        const barraLivres   = document.getElementById("barraLivres");
        const barraTotal    = document.getElementById("barraTotal");

        if (barraOcupados && barraLivres && barraTotal) {
            const percOcupados = (ocupados / total) * 100;
            const percLivres   = (livres   / total) * 100;

            barraOcupados.style.width = `${percOcupados}%`;
            barraLivres.style.width   = `${percLivres}%`;
            barraTotal.style.width    = "100%";
        }

        // ----------------------------------------------------
        // Valores numéricos
        // ----------------------------------------------------
        const vOcupados = document.getElementById("valorOcupados");
        const vLivres   = document.getElementById("valorLivres");
        const vTotal    = document.getElementById("valorTotal");

        if (vOcupados) vOcupados.textContent = ocupados;
        if (vLivres)   vLivres.textContent   = livres;
        if (vTotal)    vTotal.textContent    = total;

        const resumo = document.getElementById("resultadoOcupacao");
        if (resumo) resumo.innerHTML = "";

    } catch {
        const resumo = document.getElementById("resultadoOcupacao");
        if (resumo) resumo.textContent = "Erro ao obter ocupação.";
    }
}

 
// ------------------------------------------------------------
// Mostrar ou esconder secções extra (Estado e Ocupação)
// Apenas visíveis para o nosso parque
// ------------------------------------------------------------
function atualizarExtras() {
    if (parqueSelecionado && isMeuParque(parqueSelecionado)) {
        document.getElementById("extra-wrapper").style.display = "grid";
    } else {
        document.getElementById("extra-wrapper").style.display = "none";
        document.getElementById("resultadoEstado").innerHTML = "";

        const resumo = document.getElementById("resultadoOcupacao");
        if (resumo) resumo.innerHTML = "";
    }
}


// ------------------------------------------------------------
// Atualização automática da informação (a cada 10 segundos)
// ------------------------------------------------------------
function iniciarRefreshAutomatico() {
    setInterval(() => {
        if (!parqueSelecionado) return;

        // Atualizar informação principal de forma segura
        carregarInfoSegura(parqueSelecionado);

        // Atualizar informação adicional apenas para o nosso parque
        if (isMeuParque(parqueSelecionado)) {
            carregarEstado();
            carregarOcupacao();
        }
    }, 10000);
}


// ------------------------------------------------------------
// Ponto de entrada da página (após carregar o HTML)
// ------------------------------------------------------------
window.onload = () => {
    carregarParques();                                // Lista inicial de parques
    document.getElementById("btnCusto").onclick = calcularCusto;
    document.getElementById("btnRefreshLista").onclick = carregarParques;
    iniciarRefreshAutomatico();                       // Refresh periódico
};
