from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .category import LINE_TYPES

PAYMENT_METHODS = [
    ("cash", "Dinheiro"),
    ("transfer", "Transferência bancária"),
    ("debit", "Cartão de débito"),
    ("credit", "Cartão de crédito"),
    ("mobile", "Pagamento móvel"),
    ("other", "Outro"),
]


class BudgetLine(models.Model):
    _name = "financial.budget.line"
    _description = "Linha de orçamento"
    _order = "sequence, due_date, id"

    budget_id = fields.Many2one(
        "financial.budget", "Orçamento", required=True, ondelete="cascade", index=True
    )
    sequence = fields.Integer(default=10)
    line_type = fields.Selection(LINE_TYPES, "Tipo", required=True, default="expense")
    name = fields.Char("Descrição", required=True)
    category_id = fields.Many2one(
        "financial.budget.category", "Categoria",
        domain="[('category_type', '=', line_type)]",
    )
    goal_id = fields.Many2one("financial.budget.goal", "Meta")
    template_id = fields.Many2one(
        "financial.budget.template", "Item fixo", readonly=True, ondelete="set null"
    )
    is_fixed = fields.Boolean("Fixo", compute="_compute_is_fixed", store=True)
    quantity = fields.Float("Qtd.", default=1.0)
    unit_price = fields.Monetary("Valor unitário")
    amount_planned = fields.Monetary("Previsto", compute="_compute_planned", store=True)
    amount_actual = fields.Monetary("Real")
    difference = fields.Monetary(
        "Diferença", compute="_compute_difference", store=True,
        help="Positivo é favorável: gastou menos, ou recebeu/poupou mais, que o previsto.",
    )
    paid = fields.Boolean("Concluído")
    due_date = fields.Date("Vencimento")
    payment_method = fields.Selection(PAYMENT_METHODS, "Forma de pagamento")
    note = fields.Char("Notas")

    currency_id = fields.Many2one(related="budget_id.currency_id")
    user_id = fields.Many2one(related="budget_id.user_id", store=True, index=True)
    company_id = fields.Many2one(related="budget_id.company_id", store=True)
    budget_date = fields.Date(related="budget_id.budget_date", store=True, string="Período")

    _sql_constraints = [
        (
            "values_positive",
            "CHECK(quantity >= 0 AND unit_price >= 0 AND amount_actual >= 0)",
            "Quantidade e valores não podem ser negativos.",
        ),
    ]

    @api.depends("template_id")
    def _compute_is_fixed(self):
        for line in self:
            line.is_fixed = bool(line.template_id)

    @api.depends("quantity", "unit_price")
    def _compute_planned(self):
        for line in self:
            line.amount_planned = line.quantity * line.unit_price

    @api.depends("amount_planned", "amount_actual", "paid", "line_type")
    def _compute_difference(self):
        for line in self:
            if not (line.paid or line.amount_actual):
                line.difference = 0
            elif line.line_type == "expense":
                line.difference = line.amount_planned - line.amount_actual
            else:
                line.difference = line.amount_actual - line.amount_planned

    @api.onchange("paid")
    def _onchange_paid(self):
        if self.paid and not self.amount_actual:
            self.amount_actual = self.amount_planned

    @api.onchange("category_id")
    def _onchange_category_id(self):
        if self.category_id and not self.name:
            self.name = self.category_id.name

    def _check_budget_open(self):
        if any(line.budget_id.state == "done" for line in self):
            raise UserError(_("Reabra o orçamento antes de o alterar."))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_budget_open()
        return lines

    def write(self, vals):
        self._check_budget_open()
        result = super().write(vals)
        self._check_budget_open()
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_done(self):
        self._check_budget_open()
