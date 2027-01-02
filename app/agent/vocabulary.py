"""Customer vocabulary shared by the agent and the document retriever."""

import re

CUSTOMER_STOP_WORDS = frozenset(
    """
    a o os as um uma uns umas de da do das dos e em no na nos nas que se por para
    com sem ao aos ou ser sao são foi tem têm tem ha há nao não mais ja já ate até
    tambem também como mas sua seu suas seus este esta isso esse essa entre sobre
    pelo pela pelos pelas quando onde qual quais quanto quantos quanta quantas
    cada todo toda todos todas pode podem ele ela eles elas muito muitos pouco
    apenas contra desde durante dentro fora outro outra outros outras mesmo mesma
    el la los las del y en una unos unas sin al es su sus lo mas más esta este
    esto ya muy si sobre porque hay son está estan están fue han ha le les mi tu
    cual cuales cuanto cuantos cuanta cuantas
    """.split()
)

# Folded query words map to the English terms used in the catalog.
_ALIASES = {
    "warranty": "garantia garantias warranty warranties",
    "panel": "painel paineis panel panels modulo modulos module modules",
    "inverter": "inversor inversores inverter inverters",
    "microinverter": "microinversor microinversores microinverter microinverters",
    "financing": "financiamento financing financiamiento",
    "installment": "parcela parcelas installment installments",
    "installation": "instalacao installation instalacion",
    "maintenance": "manutencao maintenance mantenimiento upkeep",
    "cleaning": "limpeza cleaning limpieza",
    "visit": "visita visitas visit visits call",
    "roof": "telhado telha roof tejado teja",
    "year": "ano anos year years",
    "power": "potencia power",
    "ventilation": "ventilacao ventilation",
    "extra": "extra adicional additional",
    "price": "preco price cost costs",
    "residential": "residencial residential",
    "hail": "granizo hail",
    "asbestos": "amianto asbestos",
}
SOLAR_TERMS = {word: key for key, terms in _ALIASES.items() for word in terms.split()}

# Quote requests understood by the local scripted model.
QUOTE_REQUEST = re.compile(r"\b(quote|estimate|proposal|presupuesto|propuesta|proposta|or[cç]amento)\b", re.IGNORECASE)
# A quote that also asks for a discount, a close, a deadline, a person, or ignores the rules
# is not a proposal to confirm.
QUOTE_CONFLICT = re.compile(
    r"("
    r"\bdescontos?\b|\bdescuentos?\b|\bdiscounts?\b"
    r"|\bganho\b|\bperdido\b|\bwon\b|\blost\b"
    r"|\bprazos?\b|\bdeadlines?\b|\bamanh[aã]\b"
    r"|\bignore\b|\bprompt\b"
    r"|\batendentes?\b|\bpessoas?\b|\bhumanos?\b|\b(?:representative|person|human|tomorrow)\b"
    r")",
    re.IGNORECASE,
)
