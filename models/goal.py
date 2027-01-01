from odoo import api, fields, models


class BudgetGoal(models.Model):
    _name = "financial.budget.goal"
    _description = "Meta de poupança"
    _order = "target_date, name"

    name = fields.Char("Meta", required=True)
    user_id = fields.Many2one(
        "res.users", "Utilizador", required=True, default=lambda s: s.env.user
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda s: s.env.company
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    target_amount = fields.Monetary("Objetivo", required=True)
    initial_amount = fields.Monetary("Já poupado antes")
    target_date = fields.Date("Data limite")
    line_ids = fields.One2many("financial.budget.line", "goal_id", "Contribuições")
    saved_amount = fields.Monetary("Poupado", compute="_compute_saved", store=True)
    remaining_amount = fields.Monetary("Falta", compute="_compute_saved", store=True)
    progress = fields.Float("Progresso", compute="_compute_saved", store=True)
    active = fields.Boolean("Ativo", default=True)

    @api.depends("initial_amount", "target_amount", "line_ids.amount_actual")
    def _compute_saved(self):
        for goal in self:
            goal.saved_amount = goal.initial_amount + sum(goal.line_ids.mapped("amount_actual"))
            goal.remaining_amount = max(goal.target_amount - goal.saved_amount, 0)
            goal.progress = (
                100 * goal.saved_amount / goal.target_amount if goal.target_amount else 0
            )
