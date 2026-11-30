import re


def normalizar_numero(numero):
    digitos = re.sub(r"\D", "", str(numero or ""))
    if digitos.startswith("55") and len(digitos) in (12, 13):
        prefixo, local = digitos[:4], digitos[4:]
        if len(local) == 9 and local[0] == "9":
            local = local[1:]
        elif len(local) == 8:
            local = "9" + local
        return prefixo + local
    return digitos


def autorizado(numero, permitidos):
    alvo = normalizar_numero(numero)
    return bool(alvo) and any(alvo == normalizar_numero(item) for item in permitidos)


def confirmar_sim(texto):
    return re.sub(r"[^\w]", "", texto or "", flags=re.UNICODE).casefold() == "sim"
