"""Il browser non può costruire il contesto interno o fingersi WhatsApp."""
def ingresso(dati):
    puliti={k:v for k,v in dati.items() if not k.startswith("_") and k!="dialogo"}
    if puliti.get("canale")=="whatsapp":
        puliti.pop("canale")
    return puliti


def host_valido(host, porta, schema, rete, mark_iv):
    if (not rete and mark_iv is None) or schema=="https":
        return True
    return host.lower() in (f"127.0.0.1:{porta}", f"localhost:{porta}", f"[::1]:{porta}")
