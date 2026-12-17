System.register(["react", "@grafana/data"], function (exports) {
    let React, PanelPlugin;
    const API = "http://localhost:8000";
    const points = [
        ["Origem", "origin", "-5.827997", "-35.210707"],
        ["Destino", "destination", "-5.860182", "-35.213977"]
    ];
    const routeLabels = {shortest: "Menor distância", reference: "Referência", dynamic: "Dinâmica"};
    const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});

    async function request(path, options = {}) {
        const response = await fetch(API + path, {...options, credentials: "include"});
        const result = await response.json();
        if (!response.ok) {
            if (response.status === 401) throw new Error("Entre no Keyrock para continuar.");
            if (response.status === 403) throw new Error("A conta atual não tem esta permissão.");
            throw new Error(typeof result.detail === "string" ? result.detail : "Falha na API (HTTP " + response.status + ").");
        }
        return result;
    }

    function Workbench() {
        const h = React.createElement;
        const [identity, setIdentity] = React.useState(null);
        const [message, setMessage] = React.useState("Consultando a sessão do Keyrock…");
        const [busy, setBusy] = React.useState(false);
        const [route, setRoute] = React.useState(null);
        const [messages, setMessages] = React.useState([]);
        const [diagnostic, setDiagnostic] = React.useState(null);
        React.useEffect(() => {
            let mounted = true;
            request("/auth/me").then(user => {
                if (mounted) { setIdentity(user); setMessage(""); }
            }).catch(error => {
                if (mounted) setMessage(error.message);
            });
            return () => { mounted = false; };
        }, []);

        async function run(action) {
            setBusy(true);
            setMessage("");
            try { await action(); }
            catch (error) { setMessage(error.message); }
            finally { setBusy(false); }
        }

        function post(path, body) {
            return request(path, {
                method: "POST",
                headers: {"Content-Type": "application/json", "X-CSRF-Token": identity.csrf_token},
                body: JSON.stringify(body)
            });
        }

        function compare(event) {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            const body = Object.fromEntries(points.map(([, key]) => [key, {
                latitude: Number(form.get(key + "-lat")),
                longitude: Number(form.get(key + "-lon"))
            }]));
            setRoute(null);
            run(async () => setRoute(await post("/routes/compare", body)));
        }

        function chat(event) {
            event.preventDefault();
            const question = String(new FormData(event.currentTarget).get("question")).trim();
            if (!question) return;
            run(async () => {
                const answer = await post("/agent/chat", {question});
                setMessages(previous => [...previous, {question, ...answer}]);
            });
        }

        const field = (label, name, initial, limit) => h("label", {key: name, style: {display: "grid", gap: 3}},
            label, h("input", {name, type: "number", min: -limit, max: limit, step: "any", required: true, defaultValue: initial}));
        const button = (text, props = {}) => h("button", {disabled: busy, ...props}, text);
        const json = value => h("pre", {style: {whiteSpace: "pre-wrap"}}, JSON.stringify(value, null, 2));
        const status = h("p", {role: "status", "aria-live": "polite"}, busy ? "Processando…" : message);
        if (!identity) return h("section", {style: {padding: 16}}, status,
            h("a", {href: API + "/auth/login?destination=grafana"}, "Entrar com Keyrock"));
        return h("section", {style: {padding: 16, height: "100%", overflow: "auto", display: "grid", gap: 14}},
            h("div", null, h("p", null, identity.username + " · " + identity.roles.join(", ") + " · Dados sintéticos"),
                button("Sair do Keyrock", {onClick: () => run(async () => {
                    const logout = await post("/auth/logout", {});
                    setIdentity(null); setRoute(null); setMessages([]); setDiagnostic(null);
                    setMessage(logout.revocation_confirmed ? "Sessão encerrada." : "Sessão local encerrada. O Keyrock não confirmou a revogação.");
                })}), status),
            h("form", {onSubmit: compare},
                h("h3", null, "Calcular novas rotas"),
                ...points.map(([name, key, lat, lon]) => h("fieldset", {key, disabled: busy,
                    style: {display: "flex", gap: 12, marginBottom: 8}}, h("legend", null, name),
                    field("Latitude", key + "-lat", lat, 90), field("Longitude", key + "-lon", lon, 180))),
                button("Comparar rotas", {type: "submit"}),
                route && h("div", null,
                    h("p", null, "Economia da rota dinâmica: " + number.format(route.time_saved_s) + " s"),
                    h("table", null, h("thead", null, h("tr", null, ...["Alternativa", "Distância (m)", "Tempo com tráfego (s)"].map(
                        title => h("th", {key: title, scope: "col"}, title)))),
                    h("tbody", null, ...Object.entries(route.routes).map(([key, value]) => h("tr", {key},
                        h("th", {scope: "row"}, routeLabels[key] || key),
                        h("td", null, number.format(value.distance_m)), h("td", null, number.format(value.dynamic_time_s)))))))),
            h("form", {onSubmit: chat}, h("h3", null, "Assistente de mobilidade"),
                h("label", null, "Pergunta sobre o tráfego simulado",
                    h("textarea", {name: "question", required: true, maxLength: 4000, rows: 2,
                        style: {display: "block", width: "100%"}})),
                button("Enviar pergunta", {type: "submit"}),
                ...messages.map((item, i) => h("article", {key: i}, h("strong", null, item.question),
                    h("p", {style: {whiteSpace: "pre-wrap"}}, item.answer),
                    h("small", null, [item.provider, item.model].filter(Boolean).join(" · "))))),
            identity.roles.includes("traffic_manager") && h("section", null, h("h3", null, "Diagnóstico do gestor"),
                button("Consultar diagnóstico", {onClick: () => run(async () => setDiagnostic(await request("/admin/diagnostics")))}),
                diagnostic && json(diagnostic)));
    }

    return {
        setters: [
            function (module) { React = module.default || module; },
            function (module) { PanelPlugin = module.PanelPlugin; }
        ],
        execute: function () { exports("plugin", new PanelPlugin(Workbench)); }
    };
});
