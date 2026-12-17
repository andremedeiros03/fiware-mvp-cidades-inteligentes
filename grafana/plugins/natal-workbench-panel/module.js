System.register(["react", "@grafana/data"], function (exports) {
    let React, PanelPlugin;
    const API = "http://localhost:8000";
    const points = [
        ["Origem", "origin", "-5.827997", "-35.210707"],
        ["Destino", "destination", "-5.860182", "-35.213977"]
    ];
    const routeLabels = {shortest: "Menor distância", reference: "Referência", dynamic: "Dinâmica"};
    const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});
    const observationTime = new Intl.DateTimeFormat("pt-BR", {
        dateStyle: "short", timeStyle: "short", timeZone: "America/Fortaleza"
    });

    function routeResult(h, route) {
        const {dynamic, reference} = route.routes;
        const samePath = !route.route_changed;
        const timestamp = new Date(route.observation_timestamps?.[0]);
        const summary = samePath
            ? dynamic.monitored_edges === 0
                ? "A rota dinâmica coincidiu com a referência. Nenhum trecho desse caminho tinha velocidade observada, então a estimativa usou as velocidades de referência."
                : "A rota dinâmica coincidiu com a referência mesmo após aplicar as velocidades observadas nos trechos monitorados."
            : "A rota dinâmica escolheu um caminho diferente do traçado de referência.";
        const columns = ["Alternativa", "Distância (m)", "Tempo de referência (s)", "Tempo estimado (s)", "Distância com velocidade observada"];
        return h("section", {"aria-label": "Resultado da comparação", style: {overflowX: "auto"}},
            h("p", null, summary),
            h("p", null, `Economia da rota dinâmica: ${number.format(route.time_saved_s)} s frente à rota de referência, avaliando ambas com os mesmos dados de tráfego.`),
            h("p", null, `Velocidades observadas aplicadas em ${number.format(route.coverage.updated_edges)} de ${number.format(route.coverage.total_edges)} arestas da malha.`),
            !Number.isNaN(timestamp.getTime()) && h("p", null, `Instantâneo do simulador: ${observationTime.format(timestamp)} (Fortaleza).`),
            samePath && dynamic.reference_time_s !== dynamic.dynamic_time_s &&
                h("p", null, `Nesse traçado, a estimativa passou de ${number.format(reference.reference_time_s)} s para ${number.format(dynamic.dynamic_time_s)} s.`),
            h("table", null, h("thead", null, h("tr", null, ...columns.map(title => h("th", {key: title, scope: "col"}, title)))),
                h("tbody", null, ...Object.entries(route.routes).map(([key, value]) => h("tr", {key},
                    h("th", {scope: "row"}, routeLabels[key] || key),
                    h("td", null, number.format(value.distance_m)),
                    h("td", null, number.format(value.reference_time_s)),
                    h("td", null, number.format(value.dynamic_time_s)),
                    h("td", null, `${number.format(value.monitored_distance_m)} m (${number.format(value.monitored_distance_pct)}%)`))))));
    }

    function mercator([longitude, latitude]) {
        return [(longitude + 180) / 360, (1 - Math.asinh(Math.tan(latitude * Math.PI / 180)) / Math.PI) / 2];
    }

    function mapViewport(west, south, east, north, width, height) {
        const [left, top] = mercator([west, north]);
        const [right, bottom] = mercator([east, south]);
        const padding = 28;
        const scale = Math.min((width - 2 * padding) / (right - left), (height - 2 * padding) / (bottom - top));
        const x0 = (left + right) / 2 - width / (2 * scale);
        const y0 = (top + bottom) / 2 - height / (2 * scale);
        const zoom = Math.max(0, Math.min(19, Math.round(Math.log2(scale / 256))));
        const count = 2 ** zoom;
        const tiles = [];
        for (let y = Math.max(0, Math.floor(y0 * count)); y < Math.min(count, Math.ceil((y0 + height / scale) * count)); y++) {
            for (let x = Math.floor(x0 * count); x < Math.ceil((x0 + width / scale) * count); x++) {
                const wrapped = (x + count) % count;
                tiles.push({key: zoom + "/" + x + "/" + y,
                    href: "https://tile.openstreetmap.org/" + zoom + "/" + wrapped + "/" + y + ".png",
                    x: (x / count - x0) * scale, y: (y / count - y0) * scale, width: scale / count, height: scale / count});
            }
        }
        return {
            tiles,
            project: point => {
                const [x, y] = mercator(point);
                return [(x - x0) * scale, (y - y0) * scale];
            },
            unproject: (x, y) => ({
                latitude: (Math.atan(Math.sinh(Math.PI * (1 - 2 * (y0 + y / scale)))) * 180 / Math.PI).toFixed(6),
                longitude: ((x0 + x / scale) * 360 - 180).toFixed(6)
            })
        };
    }

    function RouteMap({coverage, corridors, selection, route, onPick}) {
        const h = React.createElement;
        const boundary = coverage?.features.find(item => item.properties.kind === "routing");
        if (!boundary) return null;
        const polygons = boundary.geometry.type === "Polygon" ? [boundary.geometry.coordinates] : boundary.geometry.coordinates;
        const vertices = polygons.flat(2);
        const [west, south, east, north] = vertices.reduce(([w, s, e, n], [lon, lat]) =>
            [Math.min(w, lon), Math.min(s, lat), Math.max(e, lon), Math.max(n, lat)],
        [Infinity, Infinity, -Infinity, -Infinity]);
        const width = 720, height = 370;
        const {tiles, project, unproject} = mapViewport(west, south, east, north, width, height);
        function pick(event) {
            if (!onPick) return;
            const svg = event.currentTarget.ownerSVGElement;
            const matrix = svg.getScreenCTM();
            if (!matrix) return;
            const pointer = svg.createSVGPoint();
            pointer.x = event.clientX;
            pointer.y = event.clientY;
            const {x, y} = pointer.matrixTransform(matrix.inverse());
            onPick(unproject(x, y));
        }
        const linePath = coordinates => coordinates.map((point, i) => `${i ? "L" : "M"}${project(point).join(",")}`).join(" ");
        const geometryPath = item => {
            const geometry = item.geometry;
            if (geometry?.type === "LineString") return linePath(geometry.coordinates);
            if (geometry?.type === "MultiLineString") return geometry.coordinates.map(linePath).join(" ");
            return "";
        };
        const path = polygons.flat().map(ring => linePath(ring) + " Z").join(" ");
        const routeGeometry = route?.routes?.dynamic?.geojson;
        const routeFeatures = routeGeometry?.type === "FeatureCollection" ? routeGeometry.features : routeGeometry ? [routeGeometry] : [];
        const marker = (name, point, color) => {
            if (!point?.longitude || !point.latitude) return null;
            const [cx, cy] = project([Number(point.longitude), Number(point.latitude)]);
            return h("circle", {key: name, cx, cy, r: 6, fill: color, stroke: "#0c1421", strokeWidth: 2,
                pointerEvents: "none"}, h("title", null, name));
        };
        return h("figure", {style: {margin: "0 0 12px", maxWidth: 780}},
            h("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Mapa da área coberta pelo roteamento em Natal",
                style: {display: "block", width: "100%", background: "#0c1421", borderRadius: 8}},
                ...tiles.map(tile => h("image", {...tile, pointerEvents: "none"})),
                h("path", {d: path, fill: "#2778b7", fillOpacity: 0.22, fillRule: "evenodd", stroke: "#1761a0", strokeWidth: 2,
                    pointerEvents: "fill", style: {cursor: onPick ? "crosshair" : undefined}, onClick: pick}),
                ...(corridors?.features || []).map((feature, i) => h("path", {key: `road-${i}`, d: geometryPath(feature),
                    fill: "none", stroke: "#245780", strokeWidth: 1.5, pointerEvents: "none"})),
                ...routeFeatures.map((feature, i) => h("path", {key: `route-${i}`, d: geometryPath(feature),
                    fill: "none", stroke: "#f9ca62", strokeWidth: 4, strokeLinecap: "round", pointerEvents: "none"})),
                marker("Origem", selection.origin, "#78e3b5"), marker("Destino", selection.destination, "#ff9d9d"),
                h("text", {x: 20, y: 32, fill: "#223241", stroke: "#fff", strokeWidth: 3, paintOrder: "stroke", fontSize: 15}, "↑ N")),
            h("figcaption", {style: {paddingTop: 6}}, "Azul: área de roteamento e vias monitoradas. Verde: origem. Rosa: destino.",
                route ? " Amarelo: rota dinâmica." : "", " ",
                h("a", {href: "https://www.openstreetmap.org/copyright", target: "_blank", rel: "noopener"},
                    "© OpenStreetMap contributors")));
    }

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
        const [coverage, setCoverage] = React.useState(null);
        const [corridors, setCorridors] = React.useState(null);
        const [mapStatus, setMapStatus] = React.useState("");
        const [pickTarget, setPickTarget] = React.useState("origin");
        const [selection, setSelection] = React.useState(() => Object.fromEntries(points.map(([, key, latitude, longitude]) =>
            [key, {latitude, longitude}])));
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
        React.useEffect(() => {
            if (!identity) return;
            let mounted = true;
            setMapStatus("Carregando a área de roteamento…");
            request("/traffic/current?view=coverage").then(data => {
                if (mounted) { setCoverage(data.boundaries); setMapStatus(""); }
            }).catch(() => {
                if (mounted) setMapStatus("Não foi possível carregar a área de roteamento.");
            });
            request("/traffic/current?view=corridors").then(data => {
                if (mounted) setCorridors(data);
            }).catch(() => {});
            return () => { mounted = false; };
        }, [identity]);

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

        function pickPoint(point) {
            setSelection(previous => ({...previous, [pickTarget]: point}));
            setRoute(null);
            setPickTarget(pickTarget === "origin" ? "destination" : "origin");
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

        const field = (label, key, coordinate, suffix, limit) => {
            const name = key + suffix;
            return h("label", {key: name, style: {display: "grid", gap: 3}}, label,
                h("input", {name, type: "number", min: -limit, max: limit, step: "any", required: true,
                    value: selection[key][coordinate], onChange: event => {
                        const value = event.currentTarget.value;
                        setSelection(previous => ({...previous, [key]: {...previous[key], [coordinate]: value}}));
                        setRoute(null);
                    }}));
        };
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
                coverage && h("div", {role: "group", "aria-label": "Ponto a marcar no mapa", style: {display: "flex", gap: 8}},
                    ...points.map(([name, key]) => button("Marcar " + name.toLowerCase(), {key, type: "button",
                        "aria-pressed": pickTarget === key, onClick: () => setPickTarget(key)}))),
                coverage && h("p", {"aria-live": "polite"}, "Clique na área azul para marcar " +
                    (pickTarget === "origin" ? "a origem." : "o destino.")),
                h(RouteMap, {coverage, corridors, selection, route, onPick: busy ? null : pickPoint}),
                mapStatus && h("p", {role: "status"}, mapStatus),
                ...points.map(([name, key]) => h("fieldset", {key, disabled: busy,
                    style: {display: "flex", gap: 12, marginBottom: 8}}, h("legend", null, name),
                    field("Latitude", key, "latitude", "-lat", 90), field("Longitude", key, "longitude", "-lon", 180))),
                button("Comparar rotas", {type: "submit"}),
                route && routeResult(h, route)),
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
