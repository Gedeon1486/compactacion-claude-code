"""Mide si compactar el contexto de Claude Code a tiempo ahorra tokens.

Lee los registros locales de Claude Code (~/.claude/projects/*/*.jsonl, con sus subagentes) y produce:
  datos/compactaciones.csv  una fila por compactación (fecha, modelo, disparador, tokens antes/después, ahorro)
  datos/periodos.csv        sesiones largas antes y después de adoptar el flujo
  figuras/compactaciones.png, figuras/contexto_medio.png

Ahorro de una compactación = tokens de caché que no se releyeron:
  (contexto antes - contexto después) × llamadas siguientes (hasta la próxima compactación o el fin de la sesión),
  cortando en la llamada en que la sesión SIN compactar habría llegado de todos modos a la autocompactación (967 K).
Costo en USD a tarifa de API (por millón: entrada, salida, lectura de caché; escritura de caché = 1.25 × entrada).
Solo sirve para ponderar: una suscripción no cobra por token.

Uso:  python scripts/analizar.py [--flujo 2026-11-11] [--desde 2026-10-09]
"""
import argparse, csv, datetime as dt, glob, json, os
from collections import defaultdict

TARIFAS = {"opus": (4.0, 20.0, 0.20), "sonnet": (2.0, 10.0, 0.10), "fable": (8.0, 40.0, 0.20), "haiku": (0.10, 0.50, 0.01)}
CAMPOS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
AUTO_VIEJA = 967_000
UTC = dt.timezone.utc
AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def modelo_de(m):
    return next((k for k in TARIFAS if k in (m or "")), "otro")


def usd(mod, u):
    i, o, r = TARIFAS.get(mod, (0, 0, 0))
    return (u["input_tokens"] * i + u["output_tokens"] * o + u["cache_creation_input_tokens"] * i * 1.25
            + u["cache_read_input_tokens"] * r) / 1e6


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def leer(f):
    llam, eventos = {}, []
    for linea in open(f, encoding="utf-8", errors="ignore"):
        try:
            d = json.loads(linea)
        except Exception:
            continue
        if d.get("subtype") == "compact_boundary":
            cm = d.get("compactMetadata", {})
            eventos.append({"t": ts(d["timestamp"]), "trig": cm.get("trigger"), "pre": cm.get("preTokens") or 0,
                            "post": cm.get("postTokens")})
            continue
        m = d.get("message")
        if not isinstance(m, dict) or "usage" not in m or not d.get("timestamp") or "synthetic" in str(m.get("model", "")):
            continue
        u = {k: (m["usage"].get(k) or 0) for k in CAMPOS}
        k = (m.get("id") or d.get("uuid"), d.get("requestId"))
        if k in llam:
            for c in CAMPOS:
                llam[k]["u"][c] = max(llam[k]["u"][c], u[c])
        else:
            llam[k] = {"t": ts(d["timestamp"]), "mod": modelo_de(m.get("model")), "u": u}
    for c in llam.values():
        c["ctx"] = c["u"]["input_tokens"] + c["u"]["cache_creation_input_tokens"] + c["u"]["cache_read_input_tokens"]
    return sorted(llam.values(), key=lambda c: c["t"]), sorted(eventos, key=lambda e: e["t"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flujo", default="2026-11-11")
    ap.add_argument("--desde", default="2026-10-09")
    ap.add_argument("--raiz", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--solo-figuras", action="store_true",
                    help="redibuja las figuras (español e inglés) desde los CSV de datos/, sin releer los registros")
    a = ap.parse_args()
    flujo = dt.datetime.fromisoformat(a.flujo).replace(tzinfo=UTC)
    desde = dt.datetime.fromisoformat(a.desde).replace(tzinfo=UTC)
    if a.solo_figuras:
        leer_csv = lambda n: list(csv.DictReader(open(os.path.join(AQUI, "datos", n), encoding="utf-8")))
        for idioma in ("es", "en"):
            graficar(leer_csv("compactaciones.csv"), leer_csv("periodos.csv"), flujo, desde, idioma)
        return
    comp, ses = [], []
    for f in sorted(glob.glob(os.path.join(a.raiz, "*", "*.jsonl"))):
        L, ev = leer(f)
        if not L:
            continue
        sub = []
        for g in glob.glob(os.path.join(f[:-6], "subagents", "agent-*.jsonl")):
            sub += leer(g)[0]
        mods = defaultdict(float)
        for c in L + sub:
            mods[c["mod"]] += usd(c["mod"], c["u"])
        mod = max(mods, key=mods.get)
        ses.append({"ini": L[0]["t"], "n_main": len(L), "n": len(L) + len(sub), "mod": mod,
                    "ctx": sum(c["ctx"] for c in L + sub), "lec": sum(c["u"]["cache_read_input_tokens"] for c in L + sub),
                    "usd": sum(mods.values()), "ctx_max": max(c["ctx"] for c in L), "ncomp": len(ev)})
        for i, e in enumerate(ev):
            fin = ev[i + 1]["t"] if i + 1 < len(ev) else None
            sig = [c for c in L if c["t"] > e["t"] and (fin is None or c["t"] < fin)]
            post = e["post"] if e["post"] is not None else (sig[0]["ctx"] if sig else 0)
            caida = max(e["pre"] - post, 0)
            ahorro = 0
            for c in sig:
                if c["ctx"] + caida >= AUTO_VIEJA:
                    break
                ahorro += caida
            tasa = TARIFAS.get(mod, (0, 0, 0))[2]
            comp.append({"fecha": e["t"].strftime("%Y-%m-%d %H:%M"), "modelo": mod, "disparador": e["trig"],
                         "periodo": "despues" if e["t"] >= flujo else "antes", "antes_K": round(e["pre"] / 1e3),
                         "despues_K": round(post / 1e3), "llamadas_siguientes": len(sig),
                         "ahorro_M": round(ahorro / 1e6, 1), "ahorro_usd": round(ahorro * tasa / 1e6, 2)})

    os.makedirs(os.path.join(AQUI, "datos"), exist_ok=True)
    os.makedirs(os.path.join(AQUI, "figuras"), exist_ok=True)
    comp.sort(key=lambda r: r["fecha"])
    with open(os.path.join(AQUI, "datos", "compactaciones.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(comp[0]))
        w.writeheader(); w.writerows(comp)

    print("== Compactaciones por periodo y disparador ==")
    g = defaultdict(list)
    for r in comp:
        g[(r["periodo"], r["disparador"])].append(r)
    for k, rs in sorted(g.items()):
        print(f"{k[0]:8} {k[1]:6} n={len(rs):3d}  antes medio={sum(r['antes_K'] for r in rs)/len(rs):5.0f} K  "
              f"ahorro={sum(r['ahorro_M'] for r in rs):6.0f} M tokens  USD {sum(r['ahorro_usd'] for r in rs):6.1f}")

    per = []
    for nombre, d, h in (("antes", desde, flujo), ("despues", flujo, dt.datetime.now(UTC))):
        S = [s for s in ses if s["n_main"] >= 60 and d <= s["ini"] < h]
        n = sum(s["n"] for s in S)
        fila = {"periodo": nombre, "desde": d.date(), "hasta": h.date(), "sesiones": len(S), "llamadas": n,
                "ctx_medio_K": round(sum(s["ctx"] for s in S) / n / 1e3), "lectura_cache_M": round(sum(s["lec"] for s in S) / 1e6),
                "usd": round(sum(s["usd"] for s in S)), "usd_por_llamada": round(sum(s["usd"] for s in S) / n, 3),
                "pico_mediano_K": round(sorted(s["ctx_max"] for s in S)[len(S) // 2] / 1e3),
                "sesiones_con_compactacion": sum(1 for s in S if s["ncomp"])}
        per.append(fila)
    with open(os.path.join(AQUI, "datos", "periodos.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(per[0]))
        w.writeheader(); w.writerows(per)
    print("\n== Sesiones de 60 llamadas o más ==")
    for p in per:
        print(p)

    for idioma in ("es", "en"):
        graficar(comp, per, flujo, desde, idioma)


TEXTOS = {
    "es": {"auto": "Automática", "flujo": "  flujo de compactación (11-nov)", "aviso": "aviso del hook: 250 K",
           "app": "autocompactación «Automático» de la app (≈ 367 K, visto 7-dic)",
           "y1": "Contexto al compactar (miles de tokens)",
           "t1": "¿En qué tamaño de contexto se compactó? (sesiones de este PC)",
           "barras": ["Antes\n9-oct a 10-nov", "Después\n11-nov a 7-dic"], "y2": "Contexto medio por llamada (K)",
           "t2": "Cada llamada relee menos contexto", "suf": ""},
    "en": {"auto": "Automatic", "flujo": "  compaction workflow (Nov 11)", "aviso": "hook warning: 250 K",
           "app": "app's new default auto-compaction (≈ 367 K, seen Dec 7)",
           "y1": "Context at compaction (thousand tokens)",
           "t1": "How large was the context when it was compacted? (sessions on this PC)",
           "barras": ["Before\nOct 9 – Nov 10", "After\nNov 11 – Dec 7"], "y2": "Mean context per call (K)",
           "t2": "Each call re-reads less context", "suf": "_en"},
}


def graficar(comp, per, flujo, desde, idioma):
    """Figuras en español (sin sufijo) o en inglés (sufijo _en)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    T = TEXTOS[idioma]
    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=150)
    estilos = {"auto": ("#c0392b", "o", T["auto"]), "manual": ("#1f6fb2", "s", "Manual (/compact)")}
    for trig, (col, mk, lab) in estilos.items():
        rs = [r for r in comp if r["disparador"] == trig and r["fecha"] >= desde.strftime("%Y-%m-%d")]
        ax.scatter([dt.datetime.strptime(r["fecha"], "%Y-%m-%d %H:%M") for r in rs], [int(r["antes_K"]) for r in rs],
                   c=col, marker=mk, s=38, label=lab, alpha=.85, edgecolors="white", linewidths=.6)
    ax.axvline(flujo.replace(tzinfo=None), color="#444", ls="--", lw=1)
    ax.text(flujo.replace(tzinfo=None), 1010, T["flujo"], fontsize=8, va="bottom", color="#444")
    ax.axhline(250, color="#1f6fb2", lw=.8, ls=":")
    ax.text(desde.replace(tzinfo=None), 255, T["aviso"], fontsize=8, color="#1f6fb2")
    ax.axhline(367, color="#888", lw=.8, ls=":")
    ax.text(desde.replace(tzinfo=None), 372, T["app"], fontsize=8, color="#666")
    ax.set_ylim(0, 1100); ax.set_ylabel(T["y1"])
    ax.set_title(T["t1"], fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="center right")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.autofmt_xdate(); fig.tight_layout()
    fig.savefig(os.path.join(AQUI, "figuras", f"compactaciones{T['suf']}.png"))

    fig, ax = plt.subplots(figsize=(6.5, 3.6), dpi=150)
    v = [int(p["ctx_medio_K"]) for p in per]
    b = ax.bar(T["barras"], v, color=["#b0b7c3", "#1f6fb2"], width=.55)
    for r, x in zip(b, v):
        ax.text(r.get_x() + r.get_width() / 2, x + 8, f"{x} K", ha="center", fontsize=10)
    ax.set_ylabel(T["y2"])
    ax.set_title(T["t2"], fontsize=11, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(os.path.join(AQUI, "figuras", f"contexto_medio{T['suf']}.png"))


if __name__ == "__main__":
    main()
