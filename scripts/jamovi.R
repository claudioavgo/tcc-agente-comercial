args <- commandArgs(trailingOnly = TRUE)
entrada <- if (length(args) >= 1) args[1] else "results"
saida <- if (length(args) >= 2) args[2] else entrada
dir.create(saida, showWarnings = FALSE, recursive = TRUE)

suppressPackageStartupMessages(library(jmv))

niveis <- c("sucesso", "falha")
arquivo_txt <- file.path(saida, "saida-jamovi.txt")
valores <- data.frame(medida = character(), valor = character(), stringsAsFactors = FALSE)

registrar <- function(medida, valor) {
  texto <- if (is.na(valor)) "NA" else format(valor, digits = 17)
  valores[nrow(valores) + 1, ] <<- c(medida, texto)
}

ler_pares <- function(arquivo) {
  read.csv(arquivo, na.strings = "", colClasses = "character", encoding = "UTF-8")
}

mcnemar_jmv <- function(dados, linha, coluna, titulo) {
  d <- data.frame(
    a = factor(dados[[linha]], levels = niveis),
    b = factor(dados[[coluna]], levels = niveis)
  )
  names(d) <- c(linha, coluna)
  completos <- d[!is.na(d[[1]]) & !is.na(d[[2]]), ]
  discordantes <- sum(completos[[1]] != completos[[2]])
  cat("\n==== ", titulo, " ====\n", sep = "")
  cat("Pares válidos: ", nrow(completos), "; discordantes: ", discordantes, "\n", sep = "")
  if (nrow(completos) == 0) {
    cat("Sem pares válidos; o teste não foi calculado.\n")
    return(NA_real_)
  }
  r <- do.call(contTablesPaired, list(data = d, rows = linha, cols = coluna, exact = TRUE))
  print(r)
  p <- r$test$asDF[["p[exa]"]]
  if (is.na(p) && discordantes == 0) {
    cat("Sem pares discordantes: o jmv não informa o p exato; p = 1 por definição do teste.\n")
    p <- 1
  }
  cat("p exato (jmv, exact2x2): ", format(p, digits = 17), "\n", sep = "")
  p
}

sink(arquivo_txt, split = TRUE)
cat("Testes de McNemar exatos recalculados com o jmv ", as.character(packageVersion("jmv")),
    " (motor estatístico do jamovi), opção exact2x2.\n", sep = "")

arquivos_versoes <- sort(Sys.glob(file.path(entrada, "pares-versoes-*.csv")))
if (length(arquivos_versoes) == 0) stop("nenhum pares-versoes-*.csv em ", entrada)
p_versoes <- c()
for (arquivo in arquivos_versoes) {
  apelido <- sub("^pares-versoes-(.*)\\.csv$", "\\1", basename(arquivo))
  p <- mcnemar_jmv(ler_pares(arquivo), "completo", "referencia",
                   paste0("Completo contra referência, ", apelido))
  registrar(paste0("versoes_", apelido, "_p_exato"), p)
  p_versoes[apelido] <- p
}

validos <- p_versoes[!is.na(p_versoes)]
ajustados <- p.adjust(validos, method = "holm")
cat("\n==== Correção de Holm (p.adjust do R) ====\n")
for (apelido in names(p_versoes)) {
  p_holm <- if (apelido %in% names(ajustados)) ajustados[[apelido]] else NA_real_
  cat(apelido, ": p bruto = ", format(p_versoes[[apelido]], digits = 17),
      "; p ajustado = ", format(p_holm, digits = 17), "\n", sep = "")
  registrar(paste0("versoes_", apelido, "_p_holm"), p_holm)
}

modelos <- ler_pares(file.path(entrada, "pares-modelos.csv"))
apelidos_modelos <- names(modelos)[3:4]
p_modelos <- mcnemar_jmv(modelos, apelidos_modelos[1], apelidos_modelos[2],
                         paste0("Comparação entre modelos (exploratória): ",
                                apelidos_modelos[1], " e ", apelidos_modelos[2]))
registrar("modelos_p_exato", p_modelos)

arquivo_conc <- file.path(entrada, "pares-concordancia.csv")
if (file.exists(arquivo_conc)) {
  conc <- ler_pares(arquivo_conc)
  cat("\n==== Concordância geral (R base, sem jmv; o jamovi não tem kappa no núcleo) ====\n")
  pares_avaliadores <- list(
    juiz_avaliador1 = c("juiz", "avaliador1"),
    juiz_avaliador2 = c("juiz", "avaliador2"),
    avaliador1_avaliador2 = c("avaliador1", "avaliador2")
  )
  for (nome in names(pares_avaliadores)) {
    c1 <- pares_avaliadores[[nome]][1]
    c2 <- pares_avaliadores[[nome]][2]
    x <- conc[[c1]]
    y <- conc[[c2]]
    usar <- !is.na(x) & !is.na(y)
    x <- x[usar]
    y <- y[usar]
    n <- length(x)
    if (n == 0) {
      po <- NA_real_
      kappa <- NA_real_
    } else {
      categorias <- union(x, y)
      po <- mean(x == y)
      pe <- sum(sapply(categorias, function(k) mean(x == k) * mean(y == k)))
      kappa <- if (isTRUE(all.equal(pe, 1))) NA_real_ else (po - pe) / (1 - pe)
    }
    cat(nome, ": n = ", n, "; concordância = ", format(po, digits = 17),
        "; kappa = ", format(kappa, digits = 17), "\n", sep = "")
    registrar(paste0("concordancia_", nome, "_percentual"), po)
    registrar(paste0("concordancia_", nome, "_kappa"), kappa)
  }
}
sink()

write.csv(valores, file.path(saida, "jamovi-valores.csv"), row.names = FALSE, quote = FALSE)
cat("Gravados: ", arquivo_txt, " e ", file.path(saida, "jamovi-valores.csv"), "\n", sep = "")
