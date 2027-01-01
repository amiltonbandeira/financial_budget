import io

import xlsxwriter

from odoo import http
from odoo.http import content_disposition, request


class BudgetExport(http.Controller):

    @http.route("/financial_budget/xlsx", type="http", auth="user")
    def export_xlsx(self, ids="", **kwargs):
        try:
            record_ids = [int(i) for i in ids.split(",")]
        except ValueError:
            return request.not_found()
        budgets = request.env["financial.budget"].browse(record_ids).exists()
        if not budgets:
            return request.not_found()
        budgets.check_access("read")
        budgets = budgets.sorted("budget_date")
        name = budgets.name if len(budgets) == 1 else "Orcamentos"
        return request.make_response(self._build_xlsx(budgets), headers=[
            ("Content-Type",
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("Content-Disposition", content_disposition(name + ".xlsx")),
        ])

    def _build_xlsx(self, budgets):
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {"in_memory": True})
        title = book.add_format({"bold": True, "font_size": 14, "font_color": "#1F4E9D"})
        head = book.add_format({"bold": True, "bg_color": "#1F4E9D", "font_color": "white"})
        bold = book.add_format({"bold": True})
        money = book.add_format({"num_format": "#,##0.00"})
        total = book.add_format({"num_format": "#,##0.00", "bold": True, "top": 1})

        summary = book.add_worksheet("Resumo")
        columns = [
            ("Orçamento", "name"), ("Saldo anterior", "opening_balance"),
            ("Receitas previstas", "income_planned"), ("Receitas recebidas", "income_actual"),
            ("Despesas previstas", "expense_planned"), ("Despesas pagas", "expense_actual"),
            ("Poupança prevista", "saving_planned"), ("Poupança realizada", "saving_actual"),
            ("Por distribuir", "balance_planned"), ("Saldo real", "balance_actual"),
        ]
        summary.set_column(0, 0, 30)
        summary.set_column(1, len(columns) - 1, 19)
        for col, (label, _field) in enumerate(columns):
            summary.write_string(0, col, label, head)
        for row, budget in enumerate(budgets, 1):
            summary.write_string(row, 0, budget.name)
            for col, (_label, field) in enumerate(columns[1:], 1):
                summary.write_number(row, col, budget[field], money)

        payment = dict(request.env["financial.budget.line"]._fields["payment_method"].selection)
        headers = ["Descrição", "Categoria", "Vencimento", "Qtd.", "Valor unitário",
                   "Previsto", "Real", "Diferença", "Concluído", "Pagamento", "Notas"]
        for budget in budgets:
            # Budgets of different users or companies may share a month
            sheet_name = budget.budget_date.strftime("%Y-%m")
            if book.get_worksheet_by_name(sheet_name):
                sheet_name = "%s (%s)" % (sheet_name, budget.id)
            sheet = book.add_worksheet(sheet_name)
            sheet.set_column(0, 1, 28)
            sheet.set_column(2, 9, 16)
            sheet.set_column(10, 10, 30)
            sheet.write_string(0, 0, budget.name, title)
            sheet.write_string(1, 0, "Moeda: %s" % budget.currency_id.name)
            row = 3
            for label, lines in (
                ("Receitas", budget.income_line_ids),
                ("Despesas", budget.expense_line_ids),
                ("Poupança", budget.saving_line_ids),
            ):
                sheet.write_string(row, 0, label, bold)
                row += 1
                for col, header in enumerate(headers):
                    sheet.write_string(row, col, header, head)
                row += 1
                first = row
                for line in lines:
                    # write_string: user text is never evaluated as a formula
                    sheet.write_string(row, 0, line.name)
                    sheet.write_string(row, 1, line.category_id.name or "")
                    sheet.write_string(
                        row, 2, line.due_date.strftime("%d/%m/%Y") if line.due_date else "")
                    sheet.write_number(row, 3, line.quantity)
                    sheet.write_number(row, 4, line.unit_price, money)
                    sheet.write_number(row, 5, line.amount_planned, money)
                    sheet.write_number(row, 6, line.amount_actual, money)
                    sheet.write_number(row, 7, line.difference, money)
                    sheet.write_string(row, 8, "Sim" if line.paid else "Não")
                    sheet.write_string(row, 9, payment.get(line.payment_method, ""))
                    sheet.write_string(row, 10, line.note or "")
                    row += 1
                sheet.write_string(row, 0, "Total " + label.lower(), bold)
                for col, letter, field in (
                    (5, "F", "amount_planned"), (6, "G", "amount_actual"), (7, "H", "difference")
                ):
                    value = sum(lines.mapped(field))
                    if lines:
                        formula = "=SUM(%s%d:%s%d)" % (letter, first + 1, letter, row)
                        sheet.write_formula(row, col, formula, total, value)
                    else:
                        sheet.write_number(row, col, 0, total)
                row += 2
            for label, value in (
                ("Saldo do mês anterior", budget.opening_balance),
                ("Por distribuir (previsto)", budget.balance_planned),
                ("Saldo real", budget.balance_actual),
            ):
                sheet.write_string(row, 0, label, bold)
                sheet.write_number(row, 5, value, total)
                row += 1
        book.close()
        return output.getvalue()
