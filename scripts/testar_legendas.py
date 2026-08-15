"""
scripts/testar_legendas.py
==========================

Testa a revisao de legendas .srt (Fase 1 — roteiros) SEM chamar a IA — custo
zero, pensado para rodar na CI.

    python -m scripts.testar_legendas

O .srt e o unico formato aceito que NAO e um container: entra como texto puro,
e reconhecido pela linha de tempo e sai como .srt (nao como .zip). Isso o faz
percorrer um caminho proprio em quatro pontos do sistema — deteccao, extracao,
validacao e entrega —, e e esse caminho que este script exerce ponta a ponta.

O que se verifica, em tres blocos:

    1. LEITURA   — reconhecer o formato, extrair as falas e IGNORAR numero e
                   linha de tempo (corrigir um timestamp dessincroniza a
                   legenda do video inteiro dali para a frente);
    2. ESCRITA   — aplicar ajustes no lugar certo, preservando a estrutura;
    3. RECUSA    — bloquear o que corromperia o arquivo em silencio.

O bloco 3 e o que mais importa. Duas sequencias quebram o formato e nao tem
escape possivel (o .srt nao tem nenhum): uma LINHA EM BRANCO encerra o bloco e
desalinha toda a numeracao seguinte, e `-->` pode ser lido como linha de tempo.
Nesses casos o ajuste tem de ser recusado com motivo, nunca "consertado" —
mesma regra do resto do sistema: na duvida, nao escreve.

Fabrica os arquivos em diretorio temporario em vez de versionar um .srt de
exemplo: legenda e conteudo de cliente, e o `.gitignore` existe por isso.
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import ancoragem  # noqa: E402
from app.services.ancoragem import ErroAplicacao  # noqa: E402
from app.services.pacote import ErroPacote, _entregar_srt, _validar_srt  # noqa: E402
from app.worker.tasks import (  # noqa: E402
    _detectar_formato,
    _ler_texto_srt,
    _validar_e_extrair_pacote,
    _varrer_e_extrair,
)

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            print(f"          {detalhe}")
    return condicao


# ---------------------------------------------------------------------------
# Legendas de teste
# ---------------------------------------------------------------------------
# CRLF de proposito: legenda vem de ferramenta Windows na esmagadora maioria
# dos casos, e foi exatamente o CRLF que quebrou a primeira versao da deteccao
# (o `$` do modo MULTILINE casa antes do `\n`, deixando o `\r` no meio).
LEGENDA_CRLF = (
    "1\r\n"
    "00:00:01,000 --> 00:00:04,000\r\n"
    "Bem vindo ao treinamento de seguranca.\r\n"
    "\r\n"
    "2\r\n"
    "00:00:05,120 --> 00:00:08,900\r\n"
    "Aki voce vai aprender sobre os\r\n"
    "procedimentos da empresa.\r\n"
    "\r\n"
    "3\r\n"
    "00:00:09,000 --> 00:00:12,000\r\n"
    "Clique em avancar.\r\n"
)

# Variacoes reais: LF puro, hora com um digito, milissegundo com ponto (que
# algumas ferramentas geram no lugar da virgula) e BOM no inicio.
LEGENDA_LF = (
    "﻿1\n"
    "0:00:01.000 --> 0:00:04.000\n"
    "Primeira fala com acentuacao: atencao e coracao.\n"
    "\n"
    "2\n"
    "00:00:05,000 --> 00:00:07,000\n"
    "Segunda fala.\n"
)


def escrever(pasta: str, nome: str, conteudo: str, encoding: str = "utf-8") -> str:
    caminho = os.path.join(pasta, nome)
    with open(caminho, "wb") as f:
        f.write(conteudo.encode(encoding))
    return caminho


def fragmento_com(fragmentos: list[dict], trecho: str) -> dict | None:
    return next((f for f in fragmentos if trecho in f["texto"]), None)


def main() -> int:
    print("=" * 70)
    print("REVISAO DE LEGENDAS .SRT (Fase 1) - CUSTO ZERO")
    print("=" * 70)

    tmp = tempfile.mkdtemp(prefix="teste_srt_")
    trabalho = os.path.join(tmp, "trabalho")

    try:
        # ------------------------------------------------------ 1. LEITURA
        print("\n1. DETECCAO E EXTRACAO")
        origem = escrever(tmp, "curso.srt", LEGENDA_CRLF)

        checar(_detectar_formato(origem) == "srt", "reconhece .srt pelo conteudo")

        # Um .txt qualquer NAO pode ser confundido com legenda: sem linha de
        # tempo nao ha legenda, e aceitar geraria uma revisao sem ancoras.
        texto_solto = escrever(tmp, "outro.txt", "Um texto qualquer.\n\nSem tempo.\n")
        checar(
            _detectar_formato(texto_solto) is None,
            "recusa texto solto que nao tem linha de tempo",
            f"detectou={_detectar_formato(texto_solto)!r}",
        )

        formato = _validar_e_extrair_pacote(origem, trabalho)
        checar(formato == "srt", "extracao devolve o formato 'srt'")

        frags = _varrer_e_extrair(trabalho, formato)
        checar(len(frags) == 3, "extrai 3 falas", f"extraiu={len(frags)}")

        textos = [f["texto"] for f in frags]
        checar(
            not any(t.strip().isdigit() for t in textos),
            "NAO extrai o numero da legenda",
            f"textos={textos}",
        )
        checar(
            not any("-->" in t for t in textos),
            "NAO extrai a linha de tempo",
            f"textos={textos}",
        )
        multilinha = fragmento_com(frags, "procedimentos")
        checar(
            multilinha is not None and "\r\n" in multilinha["texto"],
            "mantem o bloco de duas linhas como UMA fala",
            f"texto={multilinha and multilinha['texto']!r}",
        )
        checar(
            all("-->" in (f["tela"] or "") for f in frags),
            "grava o tempo em `tela`, para localizar a fala no video",
        )
        checar(
            all(f["elemento"] == "srt:fala" for f in frags),
            "classifica como 'srt:fala'",
        )

        # Variacoes de formato que aparecem em arquivo real.
        outra = escrever(tmp, "variacoes.srt", LEGENDA_LF)
        trabalho2 = os.path.join(tmp, "trabalho2")
        f2 = _validar_e_extrair_pacote(outra, trabalho2)
        frags2 = _varrer_e_extrair(trabalho2, f2)
        checar(len(frags2) == 2, "le LF, hora de 1 digito, ms com ponto e BOM",
               f"extraiu={len(frags2)}")
        checar(
            not any("﻿" in f["texto"] for f in frags2),
            "o BOM nao entra no texto da fala",
        )
        acentuada = fragmento_com(frags2, "coracao")
        checar(acentuada is not None, "preserva acentuacao na leitura")

        # ------------------------------------------------------ 2. ESCRITA
        print("\n2. APLICACAO DE AJUSTES")
        conteudo, encoding = _ler_texto_srt(os.path.join(trabalho, "legenda.srt"))
        checar(encoding == "utf-8", "detecta o encoding do arquivo")

        alvo = fragmento_com(frags, "Aki")
        ancora = ancoragem.estreitar(alvo["ancora"], alvo["texto"], "Aki")
        depois = ancoragem.aplicar_em_conteudo(conteudo, ancora, "Aki", "Aqui")
        checar("Aqui voce vai" in depois, "aplica a correcao no lugar certo")
        checar("Aki" not in depois, "o texto antigo nao sobra")

        alvo0 = fragmento_com(frags, "Bem vindo")
        anc0 = ancoragem.estreitar(alvo0["ancora"], alvo0["texto"], "Bem vindo")
        depois = ancoragem.aplicar_em_conteudo(depois, anc0, "Bem vindo", "Bem-vindo")
        checar("Bem-vindo ao treinamento" in depois, "aplica um segundo ajuste")

        checar(
            depois.count("-->") == conteudo.count("-->"),
            "nenhuma linha de tempo foi criada ou perdida",
        )
        checar(
            depois.count("\r\n") == conteudo.count("\r\n"),
            "as quebras CRLF do arquivo sao preservadas",
        )
        try:
            _validar_srt(conteudo, depois)
            checar(True, "validacao aprova a legenda ajustada")
        except ErroPacote as e:
            checar(False, "validacao aprova a legenda ajustada", str(e))

        # ------------------------------------------------------ 3. RECUSA
        print("\n3. RECUSAS (o que NAO pode ser escrito)")
        for descricao, sugestao in [
            ("linha em branco (partiria o bloco)", "Aqui\r\n\r\nvoce"),
            ("marca de tempo '-->' no texto", "va de --> para ca"),
        ]:
            try:
                ancoragem.aplicar_em_conteudo(conteudo, ancora, "Aki", sugestao)
                checar(False, f"recusa {descricao}", "foi aplicado!")
            except ErroAplicacao as e:
                checar(bool(str(e)), f"recusa {descricao} COM motivo", str(e)[:70])

        # Tempo alterado tem de reprovar na validacao: e a defesa final contra
        # entregar uma legenda fora de sincronia com o video.
        adulterado = conteudo.replace("00:00:05,120", "00:00:05,999")
        try:
            _validar_srt(conteudo, adulterado)
            checar(False, "reprova legenda com tempo alterado", "passou!")
        except ErroPacote as e:
            checar("sincronia" in str(e), "reprova legenda com tempo alterado", str(e)[:70])

        # ------------------------------------------------------ 4. ENTREGA
        print("\n4. ENTREGA DO ARQUIVO REVISADO")
        with open(os.path.join(trabalho, "legenda.srt"), "w",
                  encoding=encoding, newline="") as f:
            f.write(depois)

        destino = os.path.join(tmp, "saida.srt")
        _entregar_srt(trabalho, destino)
        checar(os.path.getsize(destino) > 0, "entrega o .srt (nao um .zip)")

        with open(destino, "rb") as f:
            entregue = f.read().decode(encoding)
        checar(entregue == depois, "o arquivo entregue e identico ao ajustado")
        checar("Aqui voce vai" in entregue, "o ajuste esta no arquivo entregue")

        # Uma legenda vazia ou truncada nunca pode ser oferecida.
        vazio = os.path.join(tmp, "vazio")
        os.makedirs(vazio, exist_ok=True)
        escrever(vazio, "legenda.srt", "sem tempo nenhum aqui\n")
        try:
            _entregar_srt(vazio, os.path.join(tmp, "ruim.srt"))
            checar(False, "recusa entregar arquivo sem linha de tempo", "entregou!")
        except ErroPacote as e:
            checar(True, "recusa entregar arquivo sem linha de tempo", str(e)[:70])

        # -------------------------------------------------------------------
        # 7. A EXTRACAO SAIU DO WORKER (ARQ-1 / Etapa 13, 2026-08-15)
        # -------------------------------------------------------------------
        # O defeito classico da decomposicao e copiar e esquecer de apagar o
        # original: as duas copias vivem, alguem edita UMA, e elas divergem em
        # silencio — nenhum teste acusa, porque cada uma passa sozinha.
        #
        # Igualdade de resultado nao pega isso: duas copias iguais dao o mesmo
        # resultado no dia da copia, que e exatamente quando ninguem procura.
        # Por isso a trava e IDENTIDADE DE OBJETO — `tasks._extrair_de_srt` tem
        # de SER a funcao do modulo novo, nao uma igual a ela.
        #
        # E a ausencia da implementacao no worker e conferida por ARVORE
        # SINTATICA, nao por `in fonte`: este projeto ja teve tres mutacoes
        # passando verdes contra grep de fonte (v3.0, v3.2, v3.6), sempre pelo
        # mesmo motivo — a string sobrevive num comentario, num docstring ou
        # noutro bloco, e a leitura nunca acontece.
        import ast
        import subprocess

        from app.services.extracao import srt as mod_srt
        from app.worker import tasks as mod_tasks

        for nome_antigo, funcao_nova in (
            ("_parece_srt", mod_srt.detectar),
            ("_ler_texto_srt", mod_srt.ler_texto),
            ("_extrair_de_srt", mod_srt.extrair),
            ("_varrer_srt", mod_srt.varrer),
        ):
            checar(
                getattr(mod_tasks, nome_antigo) is funcao_nova,
                f"tasks.{nome_antigo} E a funcao do modulo novo (nao uma copia)",
            )

        with open(mod_tasks.__file__, encoding="utf-8") as f:
            arvore = ast.parse(f.read(), mod_tasks.__file__)
        definidas = {
            no.name
            for no in ast.walk(arvore)
            if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        sobreviventes = definidas & {
            "_parece_srt", "_ler_texto_srt", "_extrair_de_srt", "_varrer_srt"
        }
        checar(
            not sobreviventes,
            "a implementacao NAO ficou duplicada no worker",
            f"ainda definidas la: {sorted(sobreviventes)}" if sobreviventes else "",
        )

        # E o ponto da decomposicao, que nenhuma das verificacoes acima alcanca:
        # o modulo novo FUNCIONA SEM O WORKER. Comparar os resultados das duas
        # nao provaria nada — sao a mesma funcao por identidade, entao a
        # igualdade e tautologica. O que prova e rodar num processo LIMPO e
        # exigir que `app.worker.tasks` nao tenha vindo junto: e a diferenca
        # entre ter movido o texto e ter movido a dependencia.
        #
        # A sonda EXECUTA as quatro funcoes antes de perguntar, e nao apenas
        # importa o modulo. A primeira versao so importava, e uma mutacao
        # passou VERDE com `from app.worker.tasks import ...` escrito DENTRO de
        # `extrair`: import adiado nao aparece em `sys.modules` enquanto a
        # funcao nao roda. E o padrao nao e hipotetico — era exatamente o que
        # `pacote.py` fazia ate esta rodada, por causa do ciclo que a extracao
        # acabou de desfazer.
        codigo_sonda = (
            "import os, sys, tempfile\n"
            "from app.services.extracao import srt\n"
            "d = tempfile.mkdtemp()\n"
            "p = os.path.join(d, srt.NOME_INTERNO)\n"
            "open(p, 'w', encoding='utf-8').write("
            "'1\\n00:00:01,000 --> 00:00:04,000\\numa fala\\n\\n')\n"
            "srt.detectar(p); srt.ler_texto(p); srt.extrair(p, 'x'); srt.varrer(d)\n"
            "print('app.worker.tasks' in sys.modules)\n"
        )
        sonda = subprocess.run(
            [sys.executable, "-c", codigo_sonda],
            capture_output=True, text=True,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        )
        checar(
            sonda.stdout.strip() == "False",
            "o modulo novo carrega SEM arrastar o worker junto",
            (sonda.stdout + sonda.stderr).strip()[:120],
        )

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
