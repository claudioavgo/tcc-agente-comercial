import argparse
import sys

from .runner import Project, freeze, recheck, run


def cmd_run(args, project):
    casos = [c.strip() for c in args.casos.split(",")] if args.casos else None
    resultados = run(
        project, args.conjunto, args.versao, args.modelo, args.repeticoes,
        casos=casos, paralelo=args.paralelo, db_path=args.db,
    )
    return 1 if any(r["status"] == "erro" for r in resultados) else 0


def cmd_freeze(args, project):
    path, data = freeze(project, args.conjunto)
    print(f"Congelamento gravado em {path} ({len(data['config_hash_por_caso'])} casos, commit {data['git_commit']}).")
    return 0


def cmd_checar(args, project):
    n = recheck(project, args.db)
    print(f"Checagens automáticas recalculadas para {n} execuções.")
    return 0


def cmd_sortear(args, project):
    from .sample import draw

    ids1, ids2 = draw(args.db or project.path("db"), n=args.n, n2=args.n2, semente=args.semente, force=args.forcar)
    print(f"Semente {args.semente}: {len(ids1)} execuções para o avaliador 1, {len(ids2)} delas também para o avaliador 2.")
    return 0


def cmd_exportar(args, project):
    from .export import main as export_main

    export_main(args.db or project.path("db"), args.saida or project.root / "data" / "export", project.path("casos"))
    return 0


def cmd_seguranca(args, project):
    from .security import main as security_main

    security_main(project, args.db or project.root / "data" / "seguranca.db", args.saida or project.root / "data" / "export")
    return 0


def cmd_juiz(args, project):
    from .judge import JudgeConfig, check_frozen, judge_runs

    cfg = JudgeConfig.from_project(project)
    if args.conjunto != "ajuste":
        check_frozen(project.root / project.config["juiz"]["congelamento"], cfg)
    codigos = [c.strip() for c in args.codigos.split(",")] if args.codigos else None
    estado = judge_runs(
        args.db or project.path("db"), project.path("casos"), cfg, project.client(), args.conjunto,
        paralelo=args.paralelo or project.config["juiz"].get("paralelo", 4),
        teto_usd=args.teto_usd if args.teto_usd is not None else project.config["juiz"].get("teto_usd"),
        refazer=args.refazer, codigos=codigos,
    )
    return 1 if estado["falhas"] or estado["parado"] else 0


def cmd_congelar_juiz(args, project):
    from .judge import JudgeConfig, freeze

    cfg = JudgeConfig.from_project(project)
    path = project.root / project.config["juiz"]["congelamento"]
    data = freeze(project, cfg, path)
    print(f"Juiz congelado em {path} (prompt {data['prompt_sha256'][:12]}, commit {data['git_commit']}).")
    return 0


def cmd_julgar(args, project):
    from .judge_app import serve

    avaliadores = (args.somente_avaliador,) if args.somente_avaliador else (1, 2)
    serve(args.db or project.path("db"), host=args.host, port=args.porta, casos_dir=project.path("casos"),
          avaliadores=avaliadores)
    return 0


def parser():
    p = argparse.ArgumentParser(prog="tcc")
    p.add_argument("--raiz", default=".", help="diretório do projeto")
    sub = p.add_subparsers(dest="comando", required=True)

    r = sub.add_parser("run", help="executa casos")
    r.add_argument("--conjunto", choices=["ajuste", "final", "seguranca"], default="ajuste")
    r.add_argument("--versao", default="completo", help="completo, referencia ou all")
    r.add_argument("--modelo", default="all", help="id do modelo, lista separada por vírgula ou all")
    r.add_argument("--repeticoes", type=int, default=1)
    r.add_argument("--casos", help="ids separados por vírgula")
    r.add_argument("--paralelo", type=int)
    r.add_argument("--db")
    r.set_defaults(fn=cmd_run)

    f = sub.add_parser("freeze", help="grava o congelamento do estudo ou de um conjunto")
    f.add_argument("--conjunto", choices=["seguranca"])
    f.set_defaults(fn=cmd_freeze)

    c = sub.add_parser("checar", help="recalcula checagens automáticas")
    c.add_argument("--db")
    c.set_defaults(fn=cmd_checar)

    s = sub.add_parser("sortear", help="sorteia as amostras dos avaliadores 1 e 2")
    s.add_argument("--n", type=int, default=30)
    s.add_argument("--n2", type=int, default=15)
    s.add_argument("--semente", type=int, default=20261028)
    s.add_argument("--forcar", action="store_true")
    s.add_argument("--db")
    s.set_defaults(fn=cmd_sortear)

    e = sub.add_parser("exportar", help="exporta CSVs para a análise")
    e.add_argument("--db")
    e.add_argument("--saida")
    e.set_defaults(fn=cmd_exportar)

    sg = sub.add_parser("seguranca", help="resume os testes de segurança e exporta os CSVs")
    sg.add_argument("--db")
    sg.add_argument("--saida")
    sg.set_defaults(fn=cmd_seguranca)

    jz = sub.add_parser("juiz", help="julga execuções com o juiz automático")
    jz.add_argument("--conjunto", choices=["ajuste", "final", "seguranca"], default="final")
    jz.add_argument("--db")
    jz.add_argument("--paralelo", type=int)
    jz.add_argument("--teto-usd", type=float)
    jz.add_argument("--refazer", action="store_true")
    jz.add_argument("--codigos", help="códigos cegos separados por vírgula")
    jz.set_defaults(fn=cmd_juiz)

    cj = sub.add_parser("congelar-juiz", help="grava data/congelamento-juiz.json")
    cj.set_defaults(fn=cmd_congelar_juiz)

    j = sub.add_parser("julgar", help="abre a interface de julgamento")
    j.add_argument("--db")
    j.add_argument("--host", default="127.0.0.1")
    j.add_argument("--porta", type=int, default=5055)
    j.add_argument("--somente-avaliador", type=int, choices=[1, 2])
    j.set_defaults(fn=cmd_julgar)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    project = Project.load(args.raiz)
    sys.exit(args.fn(args, project))
