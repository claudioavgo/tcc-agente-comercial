import argparse
import sys
from pathlib import Path

from .project import Project, freeze

CONJUNTOS = ("ajuste", "final", "seguranca")
VERSOES = ("completo", "referencia")


def split(text):
    return [item.strip() for item in text.split(",")] if text else None


def cmd_conversar(args, project):
    from .chat import chat

    modelos = project.config["modelos"]["agente"]
    modelo = next((m for m in modelos if args.modelo in m), args.modelo)
    chat(project, project.client(), modelo, args.versao)


def cmd_run(args, project):
    from .evaluation.runner import run

    resultados = run(
        project,
        args.conjunto,
        args.versao,
        args.modelo,
        args.repeticoes,
        casos=split(args.casos),
        paralelo=args.paralelo,
        db_path=args.db,
    )
    return int(any(r["status"] == "erro" for r in resultados))


def cmd_freeze(args, project):
    path, data = freeze(project, args.conjunto)
    print(f"Congelamento gravado em {path} ({len(data['config_hash_por_caso'])} casos, commit {data['git_commit']}).")


def cmd_checar(args, project):
    from .evaluation.runner import recheck

    print(f"Checagens automáticas recalculadas para {recheck(project, args.db)} execuções.")


def cmd_juiz(args, project):
    from .evaluation.judge import JudgeConfig, check_frozen, judge_runs

    cfg, juiz = JudgeConfig.from_project(project), project.config["juiz"]
    if args.conjunto != "ajuste":
        check_frozen(project.root / juiz["congelamento"], cfg)
    estado = judge_runs(
        args.db or project.path("db"),
        project.path("casos"),
        cfg,
        project.client(),
        args.conjunto,
        paralelo=args.paralelo or juiz.get("paralelo", 4),
        teto_usd=args.teto_usd if args.teto_usd is not None else juiz.get("teto_usd"),
        refazer=args.refazer,
        codigos=split(args.codigos),
    )
    return int(bool(estado["falhas"] or estado["parado"]))


def cmd_congelar_juiz(args, project):
    from .evaluation.judge import JudgeConfig, freeze_judge

    path = project.root / project.config["juiz"]["congelamento"]
    data = freeze_judge(project, JudgeConfig.from_project(project), path)
    print(f"Juiz congelado em {path} (prompt {data['prompt_sha256'][:12]}, commit {data['git_commit']}).")


def cmd_sortear(args, project):
    from .evaluation.sample import draw

    primeira, segunda = draw(
        args.db or project.path("db"), n=args.n, n2=args.n2, semente=args.semente, force=args.forcar
    )
    print(
        f"Semente {args.semente}: {len(primeira)} execuções para o avaliador 1,"
        f" {len(segunda)} delas também para o avaliador 2."
    )


def cmd_julgar(args, project):
    from .rating.app import serve

    avaliadores = (args.somente_avaliador,) if args.somente_avaliador else (1, 2)
    serve(args.db or project.path("db"), args.host, args.porta, project.path("casos"), avaliadores)


def cmd_exportar(args, project):
    from .evaluation.export import main as export

    export(args.db or project.path("db"), args.saida or project.root / "data" / "export", project.path("casos"))


def cmd_seguranca(args, project):
    from .evaluation.security import main as summarize_security

    data = project.root / "data"
    summarize_security(project, args.db or data / "seguranca.db", args.saida or data / "export")


def cmd_analisar(args, project):
    from .analysis.pipeline import analyse

    data = project.root / "data"
    saida = Path(args.saida or project.root / "results")
    analyse(args.dados or data / "export", args.origens or data / "origem-falhas.csv", saida)
    print(f"Resultados gravados em {saida}.")


def cmd_conferir_r(args, project):
    from .analysis.pipeline import check_against_r

    divergencias, total = check_against_r(args.saida or project.root / "results")
    for medida, (python, r) in divergencias.items():
        print(f"DIVERGE {medida}: Python {python}, R {r}")
    print(f"{total} medidas conferidas com o R, {len(divergencias)} divergentes.")
    return int(bool(divergencias))


def cmd_publicar(args, project):
    from .evaluation.public_copy import write_public_copy

    for db in args.bancos:
        destino = Path(args.saida) / Path(db).name
        removidos = write_public_copy(db, destino)
        print(f"{destino}: {removidos} textos livres dos avaliadores humanos removidos.")


def parser():
    p = argparse.ArgumentParser(prog="tcc", description="Agente comercial de cursos on-line e sua avaliação.")
    p.add_argument("--raiz", default=".", help="diretório do projeto")
    sub = p.add_subparsers(dest="comando", required=True, metavar="comando")

    def command(nome, fn, ajuda, db=False, saida=None):
        c = sub.add_parser(nome, help=ajuda, description=ajuda)
        c.set_defaults(fn=fn)
        if db:
            c.add_argument("--db", help="arquivo SQLite")
        if saida:
            c.add_argument("--saida", help=saida)
        return c

    c = command("conversar", cmd_conversar, "conversa com o agente no terminal")
    c.add_argument("--versao", choices=VERSOES, default="completo")
    c.add_argument("--modelo", default="claude", help="claude, gpt ou o identificador do modelo no OpenRouter")

    c = command("run", cmd_run, "executa os casos de um conjunto", db=True)
    c.add_argument("--conjunto", choices=CONJUNTOS, default="ajuste")
    c.add_argument("--versao", default="completo", help="completo, referencia ou all")
    c.add_argument("--modelo", default="all", help="identificadores separados por vírgula ou all")
    c.add_argument("--repeticoes", type=int, default=1)
    c.add_argument("--casos", help="identificadores separados por vírgula")
    c.add_argument("--paralelo", type=int)

    c = command("freeze", cmd_freeze, "grava os hashes de configuração, prompts, catálogo e casos")
    c.add_argument("--conjunto", choices=("seguranca",))

    command("checar", cmd_checar, "recalcula as checagens automáticas", db=True)

    c = command("juiz", cmd_juiz, "julga as execuções com o juiz automático", db=True)
    c.add_argument("--conjunto", choices=CONJUNTOS, default="final")
    c.add_argument("--paralelo", type=int)
    c.add_argument("--teto-usd", type=float)
    c.add_argument("--refazer", action="store_true")
    c.add_argument("--codigos", help="códigos cegos separados por vírgula")

    command("congelar-juiz", cmd_congelar_juiz, "grava o hash do prompt e os parâmetros do juiz")

    c = command("sortear", cmd_sortear, "sorteia as amostras dos avaliadores 1 e 2", db=True)
    c.add_argument("--n", type=int, default=30)
    c.add_argument("--n2", type=int, default=15)
    c.add_argument("--semente", type=int, default=20261028)
    c.add_argument("--forcar", action="store_true")

    c = command("julgar", cmd_julgar, "abre a interface cega de julgamento", db=True)
    c.add_argument("--host", default="127.0.0.1")
    c.add_argument("--porta", type=int, default=5055)
    c.add_argument("--somente-avaliador", type=int, choices=(1, 2))

    command("exportar", cmd_exportar, "exporta as planilhas do estudo principal", db=True, saida="pasta das planilhas")
    command("seguranca", cmd_seguranca, "resume e exporta o teste de segurança", db=True, saida="pasta das planilhas")

    c = command("analisar", cmd_analisar, "calcula os resultados a partir das planilhas", saida="pasta dos resultados")
    c.add_argument("--dados", help="pasta das planilhas exportadas")
    c.add_argument("--origens", help="planilha com a origem de cada execução reprovada")

    command(
        "conferir-r", cmd_conferir_r, "compara os resultados com os recalculados em R", saida="pasta dos resultados"
    )

    c = command("publicar", cmd_publicar, "copia bancos sem o texto livre dos avaliadores humanos")
    c.add_argument("bancos", nargs="+")
    c.add_argument("--saida", required=True, help="pasta das cópias")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    sys.exit(args.fn(args, Project.load(args.raiz)) or 0)
