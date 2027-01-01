import calendar
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

MONTHS = [
    ("1", "Janeiro"), ("2", "Fevereiro"), ("3", "Março"), ("4", "Abril"),
    ("5", "Maio"), ("6", "Junho"), ("7", "Julho"), ("8", "Agosto"),
    ("9", "Setembro"), ("10", "Outubro"), ("11", "Novembro"), ("12", "Dezembro"),
]


class Budget(models.Model):
    _name = "financial.budget"
    _description = "Orçamento mensal"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "budget_date desc, id desc"

    name = fields.Char("Nome", compute="_compute_period", store=True)
    month = fields.Selection(
        MONTHS, "Mês", required=True, tracking=True,
        default=lambda s: str(fields.Date.context_today(s).month),
    )
    year = fields.Integer(
        "Ano", required=True, tracking=True,
        default=lambda s: fields.Date.context_today(s).year,
    )
    budget_date = fields.Date("Período", compute="_compute_period", store=True)
    user_id = fields.Many2one(
        "res.users", "Utilizador", required=True, readonly=True,
        default=lambda s: s.env.user,
    )
    company_id = fields.Many2one(
        "res.company", required=True, readonly=True, default=lambda s: s.env.company
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    state = fields.Selection(
        [("draft", "Rascunho"), ("confirmed", "Em execução"), ("done", "Fechado")],
        "Estado", default="draft", required=True, copy=False, tracking=True,
    )
    opening_balance = fields.Monetary("Saldo do mês anterior", tracking=True)
    note = fields.Html("Observações")

    line_ids = fields.One2many("financial.budget.line", "budget_id", "Linhas")
    income_line_ids = fields.One2many(
        "financial.budget.line", "budget_id", "Receitas",
        domain=[("line_type", "=", "income")],
    )
    expense_line_ids = fields.One2many(
        "financial.budget.line", "budget_id", "Despesas",
        domain=[("line_type", "=", "expense")],
    )
    saving_line_ids = fields.One2many(
        "financial.budget.line", "budget_id", "Reservas de poupança",
        domain=[("line_type", "=", "saving")],
    )

    income_planned = fields.Monetary("Receitas previstas", compute="_compute_totals", store=True)
    income_actual = fields.Monetary("Receitas recebidas", compute="_compute_totals", store=True)
    expense_planned = fields.Monetary("Despesas previstas", compute="_compute_totals", store=True)
    expense_actual = fields.Monetary("Despesas pagas", compute="_compute_totals", store=True)
    saving_planned = fields.Monetary("Poupança prevista", compute="_compute_totals", store=True)
    saving_actual = fields.Monetary("Poupança realizada", compute="_compute_totals", store=True)
    balance_planned = fields.Monetary("Por distribuir", compute="_compute_totals", store=True)
    balance_actual = fields.Monetary("Saldo real", compute="_compute_totals", store=True)
    need_rate = fields.Float("Necessidades", compute="_compute_totals", store=True)
    want_rate = fields.Float("Desejos", compute="_compute_totals", store=True)
    future_rate = fields.Float("Poupança e dívidas", compute="_compute_totals", store=True)
    unclassified_rate = fields.Float("Sem classificação", compute="_compute_totals", store=True)

    _sql_constraints = [
        (
            "period_unique", "unique(user_id, company_id, month, year)",
            "Já existe um orçamento para este mês e ano.",
        ),
    ]

    @api.constrains("year")
    def _check_year(self):
        for budget in self:
            if not 2000 <= budget.year <= 2100:
                raise ValidationError(_("Indique um ano entre 2000 e 2100."))

    @api.depends("month", "year")
    def _compute_period(self):
        labels = dict(MONTHS)
        for budget in self:
            if budget.month and 2000 <= budget.year <= 2100:
                budget.budget_date = date(budget.year, int(budget.month), 1)
                budget.name = "Orçamento-%s-%s" % (labels[budget.month], budget.year)
            else:
                budget.budget_date = False
                budget.name = "Orçamento"

    @api.depends(
        "opening_balance",
        "income_line_ids.amount_planned", "income_line_ids.amount_actual",
        "expense_line_ids.amount_planned", "expense_line_ids.amount_actual",
        "expense_line_ids.category_id.nature",
        "saving_line_ids.amount_planned", "saving_line_ids.amount_actual",
    )
    def _compute_totals(self):
        for budget in self:
            for key, lines in (
                ("income", budget.income_line_ids),
                ("expense", budget.expense_line_ids),
                ("saving", budget.saving_line_ids),
            ):
                budget[key + "_planned"] = sum(lines.mapped("amount_planned"))
                budget[key + "_actual"] = sum(lines.mapped("amount_actual"))
            budget.balance_planned = (
                budget.opening_balance + budget.income_planned
                - budget.expense_planned - budget.saving_planned
            )
            budget.balance_actual = (
                budget.opening_balance + budget.income_actual
                - budget.expense_actual - budget.saving_actual
            )
            by_nature = {"need": 0.0, "want": 0.0, "debt": 0.0, False: 0.0}
            for line in budget.expense_line_ids:
                by_nature[line.category_id.nature] += line.amount_planned
            income = budget.income_planned
            budget.need_rate = by_nature["need"] / income if income else 0
            budget.want_rate = by_nature["want"] / income if income else 0
            budget.future_rate = (
                (budget.saving_planned + by_nature["debt"]) / income if income else 0
            )
            budget.unclassified_rate = by_nature[False] / income if income else 0

    @api.model_create_multi
    def create(self, vals_list):
        budgets = super().create(vals_list)
        for budget in budgets:
            budget._load_fixed_items()
            previous = budget._previous_budget()
            if previous.state == "done" and not budget.opening_balance:
                budget.opening_balance = previous.balance_actual
        return budgets

    def write(self, vals):
        protected = {"month", "year", "opening_balance", "income_line_ids",
                     "expense_line_ids", "saving_line_ids", "line_ids"}
        if protected & set(vals) and any(b.state == "done" for b in self):
            raise UserError(_("Reabra o orçamento antes de o alterar."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_done(self):
        if any(b.state == "done" for b in self):
            raise UserError(_("Um orçamento fechado não pode ser apagado. Reabra-o primeiro."))

    def _previous_budget(self):
        self.ensure_one()
        previous = self.budget_date - relativedelta(months=1)
        return self.search([
            ("user_id", "=", self.user_id.id),
            ("company_id", "=", self.company_id.id),
            ("budget_date", "=", previous),
        ], limit=1)

    def _check_open(self):
        if any(b.state == "done" for b in self):
            raise UserError(_("Reabra o orçamento antes de o alterar."))

    def _load_fixed_items(self):
        for budget in self:
            last_day = calendar.monthrange(budget.year, int(budget.month))[1]
            start, end = budget.budget_date, budget.budget_date.replace(day=last_day)
            templates = self.env["financial.budget.template"].search([
                ("user_id", "=", budget.user_id.id),
                ("company_id", "=", budget.company_id.id),
                "|", ("date_start", "=", False), ("date_start", "<=", end),
                "|", ("date_end", "=", False), ("date_end", ">=", start),
            ]) - budget.line_ids.template_id
            self.env["financial.budget.line"].create([{
                "budget_id": budget.id,
                "template_id": item.id,
                "line_type": item.line_type,
                "name": item.name,
                "category_id": item.category_id.id,
                "goal_id": item.goal_id.id,
                "unit_price": item.currency_id.round(
                    item.amount / 12 if item.frequency == "yearly" else item.amount
                ),
                "due_date": budget.budget_date.replace(day=min(item.due_day, last_day))
                if item.due_day else False,
            } for item in templates])

    def action_load_fixed_items(self):
        self._check_open()
        self._load_fixed_items()

    def action_copy_previous(self):
        """Copy the previous month's non-fixed expenses and savings."""
        for budget in self:
            budget._check_open()
            previous = budget._previous_budget()
            if not previous:
                raise UserError(_("Não existe orçamento do mês anterior."))
            existing = {(l.line_type, l.name, l.category_id.id) for l in budget.line_ids}
            for line in previous.line_ids:
                key = (line.line_type, line.name, line.category_id.id)
                if line.line_type != "income" and not line.template_id and key not in existing:
                    line.copy({
                        "budget_id": budget.id, "amount_actual": 0,
                        "paid": False, "due_date": False,
                    })

    def action_bring_balance(self):
        for budget in self:
            budget._check_open()
            previous = budget._previous_budget()
            if not previous:
                raise UserError(_("Não existe orçamento do mês anterior."))
            budget.opening_balance = previous.balance_actual

    def action_confirm(self):
        self.filtered(lambda b: b.state == "draft").state = "confirmed"

    def action_close(self):
        self.filtered(lambda b: b.state == "confirmed").state = "done"

    def action_reopen(self):
        self.filtered(lambda b: b.state == "done").state = "confirmed"

    def action_export_xlsx(self):
        if not self:
            raise UserError(_("Selecione pelo menos um orçamento."))
        return {
            "type": "ir.actions.act_url",
            "url": "/financial_budget/xlsx?ids=%s" % ",".join(map(str, self.ids)),
            "target": "self",
        }
