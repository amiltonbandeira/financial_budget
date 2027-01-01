from odoo import api, fields, models

from .category import LINE_TYPES


class BudgetTemplate(models.Model):
    _name = "financial.budget.template"
    _description = "Item fixo do orçamento"
    _order = "line_type, due_day, name"

    name = fields.Char("Descrição", required=True)
    user_id = fields.Many2one(
        "res.users", "Utilizador", required=True, default=lambda s: s.env.user
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda s: s.env.company
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    line_type = fields.Selection(LINE_TYPES, "Tipo", required=True, default="expense")
    category_id = fields.Many2one(
        "financial.budget.category", "Categoria",
        domain="[('category_type', '=', line_type)]",
    )
    goal_id = fields.Many2one("financial.budget.goal", "Meta de poupança")
    amount = fields.Monetary("Valor", required=True)
    frequency = fields.Selection(
        [("monthly", "Mensal"), ("yearly", "Anual (reservar 1/12 por mês)")],
        "Frequência", required=True, default="monthly",
    )
    due_day = fields.Integer("Dia de vencimento", help="0 = sem data fixa.")
    date_start = fields.Date("Válido desde")
    date_end = fields.Date("Válido até", help="Útil para prestações e créditos.")
    active = fields.Boolean("Ativo", default=True)

    _sql_constraints = [
        ("amount_positive", "CHECK(amount >= 0)", "O valor não pode ser negativo."),
        ("due_day_range", "CHECK(due_day BETWEEN 0 AND 31)", "O dia deve estar entre 0 e 31."),
    ]

    @api.onchange("line_type")
    def _onchange_line_type(self):
        if self.category_id.category_type != self.line_type:
            self.category_id = False
        if self.line_type != "saving":
            self.goal_id = False
