import io
import zipfile
from datetime import date

from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, HttpCase, tagged, new_test_user
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestBudget(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, login="orc", groups="base.group_user", tz="Africa/Luanda")
        cls.env = cls.env(user=cls.user)
        Template = cls.env["financial.budget.template"]
        cls.salary = Template.create({"name": "Salário", "line_type": "income", "amount": 1000})
        Template.create({"name": "Renda", "amount": 300, "due_day": 31,
                         "category_id": cls.env.ref("financial_budget.category_housing").id})
        Template.create({"name": "Seguro", "amount": 120, "frequency": "yearly"})
        Template.create({"name": "Terminado", "amount": 50, "date_end": date(2026, 12, 31)})

    def _budget(self, month="2", year=2027):
        return self.env["financial.budget"].create({"month": month, "year": year})

    def test_defaults_name_and_fixed_items(self):
        with freeze_time("2026-12-31 23:30:00"):  # already 1 Jan in Luanda
            budget = self.env["financial.budget"].with_context(tz="Africa/Luanda").create({})
        self.assertEqual(budget.name, "Orçamento-Janeiro-2027")
        self.assertEqual(sorted(budget.line_ids.mapped("name")), ["Renda", "Salário", "Seguro"])
        self.assertEqual(budget.income_planned, 1000)
        self.assertEqual(budget.expense_planned, 310)
        self.assertEqual(budget.balance_planned, 690)
        budget.action_load_fixed_items()
        self.assertEqual(len(budget.line_ids), 3, "loading twice must not duplicate")

    def test_due_day_is_clamped(self):
        rent = self._budget().expense_line_ids.filtered(lambda l: l.name == "Renda")
        self.assertEqual(rent.due_date, date(2027, 2, 28))

    def test_form_like_the_user(self):
        with Form(self.env["financial.budget"]) as form:
            form.month, form.year = "3", 2027
            with form.expense_line_ids.new() as line:
                line.name, line.quantity, line.unit_price = "Ventoinha", 2, 40
                line.paid = True
                self.assertEqual(line.amount_actual, 80)
            with form.income_line_ids.new() as line:
                line.name, line.unit_price = "Biscate", 200
            with form.saving_line_ids.new() as line:
                line.name, line.unit_price = "Reserva", 100
        budget = form.record
        self.assertEqual(budget.income_planned, 1200)
        self.assertEqual(budget.expense_planned, 390)
        self.assertEqual(budget.saving_planned, 100)
        self.assertEqual(budget.balance_planned, 710)
        self.assertAlmostEqual(budget.need_rate, 300 / 1200)
        self.assertAlmostEqual(budget.future_rate, 100 / 1200)

    def test_close_carry_over_copy_and_lock(self):
        january = self._budget("12", 2026)
        line = self.env["financial.budget.line"].create(
            {"budget_id": january.id, "name": "Extra", "unit_price": 10})
        january.income_line_ids.write({"amount_actual": 1000})
        january.action_confirm()
        january.action_close()
        with self.assertRaises(UserError):
            line.unit_price = 20
        with self.assertRaises(UserError):
            line.unlink()
        with self.assertRaises(UserError):
            january.unlink()
        following = self._budget("1", 2027)
        self.assertEqual(following.opening_balance, january.balance_actual)
        following.action_copy_previous()
        following.action_copy_previous()
        self.assertEqual(len(following.line_ids.filtered(lambda l: l.name == "Extra")), 1)

    def test_goal(self):
        goal = self.env["financial.budget.goal"].create(
            {"name": "Emergência", "target_amount": 1000, "initial_amount": 100})
        self.env["financial.budget.line"].create({
            "budget_id": self._budget().id, "line_type": "saving", "name": "r",
            "goal_id": goal.id, "unit_price": 150, "amount_actual": 150})
        self.assertEqual(goal.saved_amount, 250)
        self.assertEqual(goal.progress, 25)

    @mute_logger("odoo.sql_db")
    def test_one_budget_per_month(self):
        self._budget()
        with self.assertRaises(Exception):
            self._budget()
            self.env.flush_all()

    def test_privacy(self):
        budget = self._budget()
        other = new_test_user(self.env(su=True), login="other", groups="base.group_user")
        with self.assertRaises(AccessError):
            budget.with_user(other).read(["name"])
        with self.assertRaises(AccessError):
            budget.line_ids[0].with_user(other).read(["name"])

    def test_export_and_report(self):
        budgets = self._budget("1") + self._budget("2")
        self.authenticate("orc", "orc")
        response = self.url_open(budgets.action_export_xlsx()["url"])
        self.assertEqual(response.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertIn("xl/worksheets/sheet3.xml", names)
        html = self.env["ir.actions.report"]._render_qweb_html(
            "financial_budget.report_budget_document", budgets.ids)[0]
        self.assertIn("Orçamento-Janeiro-2027", html.decode())
