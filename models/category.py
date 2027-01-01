from odoo import fields, models

LINE_TYPES = [("income", "Receita"), ("expense", "Despesa"), ("saving", "Poupança")]


class BudgetCategory(models.Model):
    _name = "financial.budget.category"
    _description = "Categoria de orçamento"
    _order = "category_type, sequence, name"

    name = fields.Char("Nome", required=True)
    sequence = fields.Integer(default=10)
    category_type = fields.Selection(LINE_TYPES, "Tipo", required=True, default="expense")
    nature = fields.Selection(
        [("need", "Necessidade"), ("want", "Desejo"), ("debt", "Dívida")],
        "Classificação 50/30/20",
        help="Usada apenas nas despesas, para a análise 50/30/20.",
    )
    active = fields.Boolean("Ativo", default=True)
