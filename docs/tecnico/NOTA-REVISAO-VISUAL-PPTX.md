# Nota de arquitetura — revisão visual de PPTX

> Escrita em **2026-09-01**, na rodada de estabilização. **Nenhuma linha de
> código foi escrita para isto**, por decisão: a rodada era de correção, não de
> funcionalidade nova. Esta nota existe para que a decisão de construir (ou
> não) seja tomada com o custo, o risco e a fronteira à vista.

## 1. O ponto de partida, que não é o que parece

O relato que originou o assunto foi *"o PPTX foi bem na revisão de texto e mal
na revisão gráfica"*. **Não houve revisão gráfica.** Nenhuma imagem daquele
arquivo foi enviada a modelo nenhum:

```
app/services/visual.py       EXTENSOES_SEM_ANALISE_VISUAL = (".pptx", ".srt")
app/worker/tasks.py          if not svc_visual.formato_tem_analise_visual(formato):
                                 ...  return []        <<< PPTX sai aqui
```

Marcar a caixa **Telas** num PPTX custa zero e não faz nada. O modelo não teve
desempenho ruim: ele não foi consultado. **Trocar de fornecedor não muda uma
linha desse resultado** — e é por isso que a primeira pergunta a fazer não é
"qual IA", é "de onde vem a imagem".

## 2. O gargalo é renderização, e é infraestrutura

Não existe renderizador de PowerPoint no projeto, e não existe em Python puro
com fidelidade aceitável. O caminho é **LibreOffice headless**:

```
soffice --headless --convert-to pdf apresentacao.pptx     # 1 PDF
→ rasterizar página a página                              # 1 PNG por slide
```

É **um pacote na VM**, não código nosso. Esta máquina de desenvolvimento tem
PowerPoint e não tem `soffice`; a produção vai para VM Linux, onde PowerPoint
não existe e `libreoffice-impress` é `apt install`. O mesmo binário serve à
geração de DOCX de um eventual resumo — vale pedir uma vez.

**Cuidado que não é óbvio:** sem as fontes de texto latino instaladas
(`fonts-liberation`, `fonts-dejavu`), a renderização sai com caixinhas no lugar
dos acentos, e a IA reportaria isso como problema visual do curso. O item A9 do
pedido de infraestrutura já pede as fontes — pelo motivo vizinho.

## 3. O que já existe e não precisa ser reconstruído

Esta é a parte barata, e é maior do que parece. A partir do momento em que
existir `[(rótulo, imagem)]`, **nada mais muda**:

| Peça pronta | O que faz |
|---|---|
| `_montar_telas` | já é o ponto único de origem de telas, com duas origens (prints do material, renderização de pacote) |
| `imagem.preparar` | reduz para 1280×720 — o custo de token é por **resolução**, e isso já foi medido: −67% de token |
| `_analisar_telas_por_ia` | lotes de 4 telas, paralelismo 6, lote perdido vira parcial sem descartar os pagos |
| `visual_json` (P0.2) | registra o que **de fato** aconteceu: encontradas, enviadas, analisadas, perdidas, e o motivo quando zero |
| `escopos_json` (P0.2) | o desfecho do escopo visual, que impede a revisão de terminar "Concluído" quando a análise falhou |
| `politica_aplicacao` | achado de escopo `Visual` é **sempre** `apenas_sugestao` — nunca escrito no arquivo |
| capturas em disco + `/captura` | o print fica disponível ao revisor, servido só por referência gravada |

**O trabalho novo é uma função**: converter o `.pptx` da pasta extraída em
imagens por slide, com o rótulo ligado ao slide de origem (`ppt/slides/slideN.xml`
→ "Slide N"), e tirar `.pptx` de `EXTENSOES_SEM_ANALISE_VISUAL` — uma linha que
muda a tela, o worker e a cobertura ao mesmo tempo, porque os três leem a mesma
lista.

## 4. Prompt e schema próprios, e por quê

**Não reaproveitar o prompt da revisão linguística**, e nem o visual atual sem
revisão. O prompt visual de hoje foi escrito para telas de curso navegável; um
slide de apresentação tem outra gramática (título/corpo, área útil, texto que
transborda a caixa, sobreposição por camada).

Schema mínimo, com o mesmo rigor de evidência do parecer:

```
{ "slide": 12,
  "regiao": "canto inferior direito",      # onde olhar, em palavras
  "problema": "texto sobreposto ao rodapé",
  "evidencia": "o parágrafo cobre a numeração do slide",
  "severidade": "Alta" }
```

`slide` é **número**, não rótulo livre: é o que liga o achado ao arquivo e
permite o revisor abrir o slide certo. `evidencia` é obrigatória pela mesma
razão do parecer — sem ela o achado sai verdadeiro, genérico e inútil
(*"melhorar o alinhamento"* serve para qualquer apresentação).

## 5. OpenAI Vision: já é possível hoje, e há um argumento a favor

`ProvedorOpenAI.analisar_telas` existe (`app/services/ia.py`), a análise de
telas tem **configuração própria** (`TIPO_VISUAL`, separada da de texto),
selecionável na tela de Cadastro desde o CFG-1 ou por
`IA_VISUAL_PROVEDOR`/`IA_VISUAL_MODELO`. **Nenhum código novo é necessário para
trocar o fornecedor da análise visual.**

E há um argumento que não é óbvio. A objeção registrada contra a OpenAI é séria:
nas medições de 17/08 ela foi a única a produzir `objetivo_indevido` —
apontamento que nasce auto-aplicável por engano e por isso é **escrito no pacote
do cliente**. Só que essa objeção é sobre **texto**. Achado visual tem escopo
`Visual`, e `politica_aplicacao` o devolve como `apenas_sugestao` *sempre*:
corrigir layout exige mexer no slide. **O risco que desqualifica a OpenAI para
texto não existe no caminho visual** — o pior caso ali é uma linha de relatório
inútil, não uma escrita indevida.

**Ressalva honesta:** existir no código não é estar validado. `analisar_telas`
da OpenAI **nunca rodou contra a API real**. A primeira execução é uma medição,
não uma entrega.

## 6. Benchmark humano: o material já existe

O deck do Santander é gabarito pronto: 84 slides, 87 edições humanas
conhecidas, e o caso concreto que originou a pergunta. O procedimento:

1. renderizar os 84 slides;
2. rodar com **um** provedor, marcar os achados;
3. comparar com a marcação humana às cegas — recall, precisão e, sobretudo, a
   **taxa de falso positivo**, que é o que mata a triagem;
4. repetir com o segundo provedor **na mesma rodada** (a regra da v3.6: comparação
   só vale dentro da mesma rodada, e todo experimento repete um controle).

**Pendência do responsável, e ela bloqueia o passo 3:** *qual slide tinha o
texto sobreposto?* No arquivo ajustado nenhuma forma foi movida ou
redimensionada, então não há como descobrir por leitura.

## 7. Custo e teto

Pelo que já está medido (US$ 0,0077/tela, 2026-08-02, imagem a 1280×720):

| Porte | Slides | Custo por execução |
|---|---|---|
| Deck típico | 40 | ~US$ 0,31 |
| Deck do Santander | 84 | **~US$ 0,65** |
| Teto atual (`IA_VISUAL_MAX_TELAS`) | 200 | ~US$ 1,54 |

Barato o bastante para não se decidir no escuro; caro o bastante para o teto
importar. **O teto já existe e já é respeitado**, e telas cortadas por ele
entram como `parcial` no registro do escopo — não somem.

**Atenção ao recalcular:** o preço do Sonnet 5 sobe 50% em 01/09/2026, e a
revisão de texto é dupla desde 28/08. Os números acima são de análise visual,
que é passada única — mas qualquer conta de "custo por revisão completa"
precisa das duas correções.

## 8. O que NÃO fazer

- **Não repetir o detector estático por geometria.** Já foi tentado e medido em
  28/08: **155 acusações num deck de 84 slides**, dominadas por falso positivo
  (acusava `SEJAM BEM-VINDOS` a 160 pt de "texto grande demais"), e **não achou**
  o parágrafo do slide 9. O resultado negativo é informação valiosa e deve
  continuar registrado.
- **Não aplicar sugestão gráfica automaticamente. Nunca.** Corrigir layout é
  mexer na geometria do slide, e o sistema não tem como validar que o resultado
  continua legível. A política já garante isso (`Visual` ⇒ `apenas_sugestao`), e
  essa garantia não deve ser afrouxada "só para o caso simples".
- **Não prometer "revisão gráfica" sem definir a fronteira** — ver §9.

## 9. A fronteira, e ela precisa ser escrita antes de vender

| Alcançável por captura estática | **Não** alcançável |
|---|---|
| sobreposição de texto | "o botão funciona" |
| corte / transbordo de caixa | "o vídeo dá play" |
| contraste aparente | "o modal abre" |
| alinhamento e respiro | animação e transição |
| tipografia inconsistente | qualquer coisa que dependa de clique |

A coluna da direita é **interação**, e nem o renderizador completo responde por
ela: a captura não clica. Isso é o P6.4 (QA funcional), outro produto, com outra
autoridade — *"reprovado para publicação"* fala de release, o nosso relatório
fala de redação.

## 10. Esforço e ordem

| # | Fatia | Esforço | Depende de |
|---|---|---|---|
| 1 | LibreOffice + fontes na VM | — | **infraestrutura** |
| 2 | Conversor `.pptx` → `[(rótulo, imagem)]`, com o rótulo ligado ao slide | 1–2 d | fatia 1 |
| 3 | Tirar `.pptx` da lista de indisponíveis; aviso vira condicional | 0,5 d | fatia 2 |
| 4 | Prompt e schema visuais próprios de slide | 1 d | — |
| 5 | Benchmark contra o deck do Santander, dois provedores, mesma rodada | 0,5 d + **~US$ 1,30** | fatias 2–4 e a resposta da §6 |

**Total: 3 a 5 dias de desenvolvimento**, mais o provisionamento. A fatia 5 é a
que decide se a funcionalidade vale ser oferecida — e ela não pode ser pulada:
oferecer revisão gráfica sem saber a taxa de falso positivo é repetir, na
dimensão visual, o problema que a revisão de texto levou meses medindo.
