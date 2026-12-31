# -*- coding: utf-8 -*-
"""لوحة التحكم: شريط جانبي RTL + شاشة لكل عملية حسب صلاحية المستخدم.
تبدأ بلوحة تحكم تفاعلية (بطاقات قابلة للنقر) تتيح Drill-down إلى دفتر
الأستاذ العام الموحّد لأي حساب في الشجرة."""
import json

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit


import config
from ui.widgets.status_strip import StatusStrip, set_forms
from ui.widgets.lazy_screen import LazyScreen as Lazy
from services import tenant
from database.database import db
from services import auth, backup
from services.audit import log_action
from models import entry_edit
from ui.coa_screen import CoaScreen
from ui.document_archive_screen import DocumentArchiveScreen
from ui.welcome_screen import WelcomeScreen
from ui.widgets.gold_price import GoldPriceBar
from ui.dashboard_screen import DashboardScreen
from ui.entities_screen import EntitiesScreen
from ui.fixing_screen import FixingScreen
from ui.general_ledger_screen import GeneralLedgerScreen
from ui.journal_screen import JournalScreen
from ui.opening_balances_screen import OpeningBalancesScreen
from ui.mfg_costs_screen import MfgCostsScreen
from ui.operations_screen import OperationsScreen
from ui.super_admin_screen import SuperAdminScreen
from ui.opening_stock_screen import OpeningStockScreen
from ui.production_screen import ProductionScreen
from ui.reports.financial_statements_screen import FinancialStatementsScreen
from ui.reports.factory_reports_screen import FactoryReportsScreen
from ui.reports.khazina_report_screen import KhazinaReportScreen
from ui.reports.vat_return_screen import VatReturnScreen
from ui.reports.year_end_screen import YearEndScreen
from ui.reports.bank_recon_screen import BankReconScreen
from ui.reports.analysis_hub_screen import AnalysisHubScreen
from ui.reports.doc_edits_screen import DocEditsScreen
from ui.deleted_docs_screen import DeletedDocsScreen
from ui.reports.day_close_screen import DayCloseScreen
from ui.reports.diagnostics_screen import DiagnosticsScreen
from ui.reports.integrity_screen import IntegrityScreen
from ui.item_history_screen import ItemHistoryScreen
from ui.sales_sets_screen import SalesSetsScreen
from ui.models_screen import ModelsScreen
from ui.sales_analytics_screen import SalesAnalyticsScreen
from ui.sales_screen import SalesScreen
from ui.purchase_invoices_screen import PurchaseInvoicesScreen
from ui.tax_sales_screen import TaxSalesScreen
from ui.tax_purchases_screen import TaxPurchasesScreen
from ui.daily_moves_screen import DailyMovesScreen
from ui.workshop_accounts_screen import WorkshopAccountsScreen
from ui.workshop_losses_screen import WorkshopLossesScreen
from ui.stocktake_screen import StocktakeScreen
from ui.subledger_screen import SubLedgerScreen
from ui.transaction_log_screen import TransactionLogScreen
from ui.vouchers_screen import VouchersScreen
from ui.customers_screen import CustomersScreen
from ui.party_groups_screen import PartyGroupsScreen
from services import karat_view as kv
from ui import theme
from ui.widgets.common import (ElidedLabel, ask, busy, err, info, run_bg,
                               save_pref, search_combo, warn)
from services import numfmt as _nf
from core import safefile

# دور مخصّص يحمل المفتاح الثابت لكل عنصر في القائمة
NAV_KEY_ROLE = QtCore.Qt.UserRole + 1
# 5.12.143: اسم القسم الوحيد المختار من الشاشة في خطة الحساب
NAV_PLAN_ROLE = QtCore.Qt.UserRole + 3
# قسمٌ داخل شاشة يظهر تحتها في القائمة (5.2.4) — (مفتاح الشاشة، اسم القسم)
NAV_SUB_ROLE = QtCore.Qt.UserRole + 2
# الشاشات التي في داخلها شاشات: يظهر بجانبها السهم، والنقر عليه يُظهر
# أقسامها تحتها، والنقر على قسمٍ يفتح الشاشة عليه مباشرةً
from services.plan import SUB_SCREENS as NAV_SUBS  # noqa: E402
# أقسامٌ في السهم تفتح شاشةً مستقلة وحدها (لا تبويباً في شاشتها الأم):
# اسم القسم ← (عنوان الشاشة المستقلة)
NAV_SUB_SCREENS = {"ملخص قسم التصنيع": "ملخص قسم التصنيع"}

# ══ إصدار ترتيب القائمة ══
# الترتيب المحفوظ على جهاز المستخدم يُطابَق بمفتاح كل شاشة (اسمها
# الافتراضي). فحين يتغيّر الترتيب المعتمد نفسه — أو تُعاد تسمية شاشات
# — يصير المحفوظ ترتيباً قديماً يحجب الجديد: الشاشات المعاد تسميتها
# تُلحق في ذيل القائمة بأسمائها الجديدة، ويبقى الترتيب القديم فوقها.
# رفع هذا الرقم يُهمل المحفوظ مرةً واحدة فيظهر الترتيب الجديد كما هو،
# ثم يُحفظ تخصيص المستخدم فوقه من جديد.
from services.account_profile import NAV_VERSION  # noqa: E402 — 13: «التحليل والدراسات» (4.46)

# ══ شاشاتٌ أُعيدت تسميتها — بلا إهمال ترتيب المستخدم ══
# المفتاح القديم يُطابَق بالجديد، والاسم القديم المعروض يُستبدل —
# فتبقى الشاشة في موضعها الذي رتّبه صاحب النظام.
NAV_RENAMES = {
    "تكاليف ورواتب قسم التصنيع": "رواتب العمال والإدارة",
    # 5.12.102
    "تقارير مبيعات وإنتاج المصنع": "تقارير المبيعات والإنتاج",
    "الحسابات وإيقاف المصانع": "الحسابات والإيقاف",
}


def relaunch_script(cmd, pid, timeout=120):
    """سطر PowerShell: انتظر خروج `pid` ثم شغّل `cmd` من مجلده."""
    import ntpath
    import os

    def folder(path):
        path = str(path)
        return ntpath.dirname(path) if "\\" in path else os.path.dirname(path)

    def q(x):
        return "'" + str(x).replace("'", "''") + "'"
    import subprocess
    exe, args = cmd[0], cmd[1:]
    # وسائط Start-Process تُضمّ بمسافاتٍ بلا اقتباس (PowerShell 5.1): مسارٌ فيه
    # مسافة ينقسم فلا يُفتح البرنامج — فنمرّرها سطراً واحداً مقتبساً كما يقرؤه
    # ويندوز (list2cmdline).
    return (f"try{{Wait-Process -Id {int(pid)} -Timeout {int(timeout)} "
            f"-ErrorAction SilentlyContinue}}catch{{}};"
            f"Start-Sleep -Milliseconds 700;"
            f"Start-Process -FilePath {q(exe)} -WorkingDirectory "
            f"{q(folder(cmd[-1]))}"
            + (f" -ArgumentList {q(subprocess.list2cmdline([str(a) for a in args]))}"
               if args else ""))


def _launch_after_exit(cmd, env, pid):
    """يشغّل `cmd` بعد خروج العملية `pid` — بمنتظِرٍ مخفيّ مستقل (5.11.7).

    ويندوز: PowerShell المدمج في النظام ينتظر خروج البرنامج ثم يفتحه — فلا
    يبدأ الجديد والقديم ما زال يمسك ملفّاته. يعيد False خارج ويندوز."""
    import os
    import subprocess
    import sys
    if not sys.platform.startswith("win"):
        return False
    ps = relaunch_script(cmd, pid)
    # بلا نافذة · مجموعة مستقلة · ويخرج من «مهمّة» البرنامج إن سُمح (فلا يُنهى
    # معه)؛ وإن رُفض الخروج من المهمّة نعيد بدونه.
    base = 0x08000000 | 0x00000200           # NO_WINDOW · NEW_PROCESS_GROUP
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    ps_exe = os.path.join(root, "System32", "WindowsPowerShell", "v1.0",
                          "powershell.exe")
    if not os.path.exists(ps_exe):
        ps_exe = "powershell.exe"
    for flags in (base | 0x01000000, base):  # BREAKAWAY_FROM_JOB أولاً
        try:
            subprocess.Popen([ps_exe, "-NoProfile", "-NonInteractive",
                              "-ExecutionPolicy", "Bypass",
                              "-WindowStyle", "Hidden", "-Command", ps],
                             env=env, close_fds=True, creationflags=flags,
                             stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True
        except Exception:                        # noqa: BLE001
            continue
    return False


def spawn_again(user=None):
    """يجهّز فتح البرنامج من جديد بعد خروج هذه النسخة (exe أو من المصدر).

    `user`: يفتح الجديد مباشرةً له بلا شاشة دخول (5.11.9) — وبلا مستخدمٍ
    تظهر شاشة الدخول (بعد استعادة بياناتٍ من فلاشة، 5.12.87)."""
    import os
    import subprocess
    import sys
    env = dict(os.environ)
    env.pop("JADEITE_CODE_DIR", None)
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        env.pop("_MEIPASS2", None)
        cmd = [sys.executable]
    else:
        import main as _m
        cmd = [sys.executable, os.path.abspath(_m.__file__)]
    if user:
        try:
            from services import login_flow
            login_flow.write_resume(user)
        except Exception:
            pass
    if not _launch_after_exit(cmd, env, os.getpid()):
        # بلا منتظِر (ليس ويندوز): الطريقة السابقة — الجديدة تنتظر
        env["GOLD_ERP_RELAUNCH"] = "1"
        subprocess.Popen(cmd, env=env, close_fds=True,
                         cwd=os.path.dirname(cmd[-1]))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.gl_screen = None
        # صلاحية الحساب السحابي: super_admin يرى كل شيء، و factory
        # يرى نظامه المحاسبي وحده بلا أي شاشة إدارية.
        self.is_super = bool(user.get("is_super")
                             or user.get("role") == "super_admin")
        # 5.9: السنة المالية التي يعمل فيها هذا المستخدم (زرّ «السنة»)
        try:
            from services import work_year
            with db(readonly=True) as _c:
                work_year.load(_c, user.get("username"))
        except Exception:
            pass
        self.setWindowTitle(self._app_title())
        try:
            from services import app_icon
            app_icon.apply(window=self)
        except Exception:
            pass
        self._dress()

        if user.get("role_local", "accountant") == "accountant":
            self.mfg_screen = Lazy(lambda: MfgCostsScreen(user), "mfg_screen")
            self.losses_screen = Lazy(lambda: WorkshopLossesScreen(user),
                                      "تسوية فواقد الورشة")
            self.sales_screen = Lazy(lambda: SalesScreen(user), "sales_screen")
            # 5.12.74: شاشة المبيعات نفسها للمشتريات ومرتجعها
            self.purchase_inv_screen = Lazy(
                lambda: PurchaseInvoicesScreen(user), "purchase_inv_screen")
            self.gl_screen = Lazy(lambda: GeneralLedgerScreen(
                user, on_edit_doc=self.open_document_for_edit), "gl_screen")
            self.analytics_screen = Lazy(lambda: SalesAnalyticsScreen(user), "analytics_screen")
            self.subledger_screen = Lazy(lambda: SubLedgerScreen(
                user, on_drill_account=self.open_ledger_by_account), "subledger_screen")
            self.dashboard_screen = Lazy(lambda: DashboardScreen(
                user, on_drill_code=self.open_ledger,
                on_open_subledger=self.open_subledger), "dashboard_screen")
            dashboard = self.dashboard_screen
            self.coa_screen = Lazy(lambda: CoaScreen(user, on_open_ledger=self.open_ledger), "coa_screen")
            self.entities_screen = Lazy(lambda: EntitiesScreen(user), "entities_screen")
            self.opening_screen = Lazy(lambda: OpeningStockScreen(user), "opening_screen")
            self.production_screen = Lazy(lambda: ProductionScreen(user), "production_screen")
            self.vouchers_screen = Lazy(lambda: VouchersScreen(user), "vouchers_screen")
            self.stocktake_screen = Lazy(lambda: StocktakeScreen(user), "stocktake_screen")
            self.fixing_screen = Lazy(lambda: FixingScreen(user), "fixing_screen")
            self.tax_sales_screen = Lazy(lambda: TaxSalesScreen(user),
                                         "tax_sales_screen")
            self.tax_purchases_screen = Lazy(
                lambda: TaxPurchasesScreen(user), "tax_purchases_screen")
            self.journal_screen = Lazy(lambda: JournalScreen(user), "journal_screen")
            self.txlog_screen = Lazy(lambda: TransactionLogScreen(user), "txlog_screen")
            self.archive_screen = Lazy(lambda: DocumentArchiveScreen(
                user, on_open_ledger=self.open_ledger), "archive_screen")

            # ══════════════════════════════════════════════════════
            #  ترتيب القائمة — ثلاث عشرة شاشة يومية ظاهرة، وما عداها
            #  تحت «الإدارة والتقارير» يُفتح بالسهم.
            # ------------------------------------------------------
            #  الترتيب هنا هو ترتيب العمل نفسه: تُفتح لوحة التحكم،
            #  يُراجَع الموديل وحركة طقمه، يُقرأ كشف الحساب، ثم دورة
            #  اليوم — وارد ← بيع ← قبض ← تسكير ← شراء ← قيد، ثم
            #  تقارير المصنع وأعمار الديون في آخر الدوام. وما يُفتح
            #  مرة في الشهر لا يزاحم ما يُفتح كل ساعة.
            # ══════════════════════════════════════════════════════
            groups = [
                (None, [
                    ("لوحة التحكم", dashboard),
                    ("دليل الموديلات", Lazy(lambda: ModelsScreen(user), "دليل الموديلات")),
                    ("حركة الطقم", Lazy(lambda: ItemHistoryScreen(user), "حركة الطقم")),
                    ("كشف حساب", self.gl_screen),
                    # 5.6.0: عمليات يومٍ واحد كلها — وفرزها بنوعها
                    ("الحركة اليومية", Lazy(lambda: DailyMovesScreen(user),
                                            "الحركة اليومية")),
                    ("الوارد من التصنيع", self.production_screen),
                    ("مبيعات/مرتجعات", self.sales_screen),
                    # 5.12.96: شاشة المبيعات نفسها للمشتريات ومرتجعها —
                    # عادت إلى القائمة بطلب المستخدم
                    ("المشتريات/مرتجع المشتريات", self.purchase_inv_screen),
                    # 5.2.4: أطقم فواتير بيعٍ مختارة — معه أم رجعت، وإلى
                    # أين ذهبت (الخزنة أو مندوبٌ آخر)، وطباعتها بالصور
                    ("المبيعات", Lazy(lambda: SalesSetsScreen(user),
                                      "المبيعات")),
                    # 5.5: فواتير ضريبية بالأطقم من الخزنة (ومرتجعها إشعار
                    # دائن) — وشراء الأطقم بفاتورةٍ ضريبية تدخل الخزنة
                    ("المبيعات الضريبية", self.tax_sales_screen),
                    ("المشتريات الضريبية", self.tax_purchases_screen),
                    ("سندات قبض/صرف", self.vouchers_screen),
                    # من يسدّد ومن يتأخّر — بعد البيع والقبض مباشرةً
                    ("العملاء — المبيعات والسداد", Lazy(
                        lambda: CustomersScreen(
                            user,
                            on_drill_account=self.open_ledger_by_account),
                        "العملاء — المبيعات والسداد")),
                    # 4.79: «عملاء الرميزان» وأمثالها — حسابٌ تجميعي
                    # تحته عملاؤه، ولكلٍّ مديونيته
                    ("مجموعات العملاء", Lazy(
                        lambda: PartyGroupsScreen(
                            user,
                            on_drill_account=self.open_ledger_by_account),
                        "مجموعات العملاء")),
                    ("التسكيرات", self.fixing_screen),
                    # 5.8.2: «المشتريات» قسمٌ داخل «المشتريات الضريبية»
                    ("القيود اليومية", self.journal_screen),
                    ("تقارير المبيعات والإنتاج", Lazy(lambda: FactoryReportsScreen(user), "تقارير المبيعات والإنتاج")),
                    # ══ التحليل والدراسات في القائمة الرئيسية (4.46) ══
                    # حركةُ الرصيد وأعمارُ الموديلات وربحيةُ الموديل
                    # أقسامٌ في شاشةٍ واحدة — تُفتح كل يوم لا كل شهر،
                    # فمكانها مع شاشات العمل لا تحت «الإدارة والتقارير».
                    ("التحليل والدراسات",
                     Lazy(lambda: AnalysisHubScreen(user),
                          "التحليل والدراسات")),
                ]),
                ("الإدارة والتقارير", [
                    ("الإغلاق اليومي", Lazy(lambda: DayCloseScreen(user),
                                            "الإغلاق اليومي")),
                    ("دليل الحسابات (شجرة الحسابات)", self.coa_screen),
                    ("التكويد الموحّد لجهات التعامل", self.entities_screen),
                    ("أرصدة الأستاذ المساعد", self.subledger_screen),
                    ("الأرصدة الافتتاحية المخزنية", self.opening_screen),
                    ("تسوية فواقد الورشة", self.losses_screen),
                    ("حسابات الورشة", Lazy(lambda: WorkshopAccountsScreen(user), "حسابات الورشة")),
                    ("الجرد الفعلي", self.stocktake_screen),
                    ("إدارة وتحويل العمليات", Lazy(lambda: OperationsScreen(user), "إدارة وتحويل العمليات")),
                    ("سجل العمليات", self.txlog_screen),
                    ("سلامة السجل (بصمة القيود)",
                     Lazy(lambda: IntegrityScreen(user),
                          "سلامة السجل (بصمة القيود)")),
                    ("صحة النظام",
                     Lazy(lambda: DiagnosticsScreen(user), "صحة النظام")),
                    # مطابقة الدفتر بكشف المصرف — كانت تُعمل بورقةٍ
                    # وقلمٍ خارج النظام، والورقة لا تُدقَّق ولا تُؤرشَف
                    ("مطابقة كشف البنك",
                     Lazy(lambda: BankReconScreen(user), "مطابقة كشف البنك")),
                    ("أرشيف المستندات والطباعة", self.archive_screen),
                    # التعديل مشروع؛ المقصود أن يكون مرئياً —
                    # فتعديلٌ يُرى يُسأل عنه، ولا يُرى لا يُسأل
                    ("من عدّل ماذا بعد الترحيل",
                     Lazy(lambda: DocEditsScreen(user),
                          "من عدّل ماذا بعد الترحيل")),
                    # 5.12.73: ما حُذف من أي عملية — ويُستعاد كما كان
                    ("المستندات المحذوفة",
                     Lazy(lambda: DeletedDocsScreen(user),
                          "المستندات المحذوفة")),
                    # الأصول الثابتة والإهلاك صارت تبويباً في شاشة
                    # المشتريات: الأصل يُشترى هناك، فإهلاكُه بجانبه
                    # 4.54: شاشة «إنزال رواتب الموظفين» أُلغيت — كل
                    # موظفٍ عاملاً أو إدارياً تُنزَل رواتبه من هنا
                    ("رواتب العمال والإدارة", self.mfg_screen),
                    ("الإقرار الضريبي (VAT)", Lazy(lambda: VatReturnScreen(user), "الإقرار الضريبي (VAT)")),
                    # ══ القوائم المالية في بندٍ واحد (4.37) ══
                    # ميزان المراجعة والقوائم الأربع وتسويات نهاية
                    # الفترة كانت ستة بنودٍ متفرّقة — صارت تبويباتٍ
                    # بترتيبها المحاسبي في شاشةٍ واحدة يسهل الوصول إليها.
                    ("القوائم المالية",
                     Lazy(lambda: FinancialStatementsScreen(user),
                          "القوائم المالية")),
                    ("تحليل مبيعات العملاء", self.analytics_screen),
                    ("إنتاج خزينة التصنيع (مطابقة)",
                     Lazy(lambda: KhazinaReportScreen(user),
                          "إنتاج خزينة التصنيع (مطابقة)")),
                    ("تهيئة أرصدة أول المدة (تاريخ القطع)", Lazy(lambda: OpeningBalancesScreen(user), "تهيئة أرصدة أول المدة (تاريخ القطع)")),
                    ("الإقفال السنوي", Lazy(lambda: YearEndScreen(user), "الإقفال السنوي")),
                ]),
            ]

            # سجل التعديل الشامل: لكل نوع مستند شاشتُه ودالة التحميل
            self.edit_targets = {
                "invoices": (self.sales_screen, "load_invoice"),
                "vouchers": (self.vouchers_screen, "load_document"),
                "wo_supply": (self.production_screen, "load_document"),
                "wo_adjust": (self.dashboard_screen, "load_document"),
                "mfg_costs": (self.mfg_screen, "refresh"),
                "fixing_ops": (self.fixing_screen, "load_document"),
                "work_orders": (self.production_screen, "load_document"),
                # 5.8.2: المشتريات العامة قسمٌ في «المشتريات الضريبية»
                "purchases": (self.tax_purchases_screen, "load_document"),
                # 5.12.83: فاتورة المشتريات العادية تُعدَّل في شاشتها
                "set_purchases": (self.tax_purchases_screen, "load_plain"),
                # 5.12.144: راتبٌ مرحّل من شاشته، وسند الفواقد من شاشته —
                # وما لا شاشة له (رصيد افتتاحي · جرد · استحقاق …) قيدُه
                "mfg_salaries": (self.mfg_screen, "load_document"),
                "workshop_losses": (self.losses_screen, "load_document"),
                "manual": (self.journal_screen, "load_document"),
                "entry": (self.journal_screen, "load_entry"),
            }
        else:  # مبيعات فقط
            self.sales_screen = Lazy(lambda: SalesScreen(user), "sales_screen")
            self.edit_targets = {}
            groups = [(None, [("المبيعات والمرتجعات", self.sales_screen)])]

        # ══════════════ قيد الصلاحيات (RBAC) ══════════════
        # شاشات الإدارة العليا **لا تُبنى إطلاقاً** لحساب المصنع، فلا
        # يمكن الوصول إليها ولو بالتنقّل اليدوي أو تعديل ملف القائمة.
        if self.is_super:
            groups.append(("الإدارة العليا", [
                ("الحسابات والإيقاف",
                 Lazy(lambda: SuperAdminScreen(user),
                      "الحسابات والإيقاف")),
            ]))

        # ══════════════════════════════════════════════════════════
        #  الشريط العلوي
        # ----------------------------------------------------------
        #  ترتيب ثابت لا يتزاحم: الهوية والبحث يميناً، ثم فراغ مرن،
        #  ثم أدوات النظام يساراً. كل عنصر بعرض محدود فلا يدفع جاره
        #  ولا يتمدّد الشريط بطول اسمٍ في قائمة.
        # ══════════════════════════════════════════════════════════
        header = QtWidgets.QFrame()
        header.setObjectName("header")
        self._header_bar = header
        h = QtWidgets.QHBoxLayout(header)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(10)

        # 5.12.116: الاسم كاملاً بلا قصّ — والعيار في قائمته بجانبه، فلا
        # يُكرَّر هنا. وما لا يتّسع يُختصر أو يُخفى كاملاً (`HeaderFit`)
        t = ElidedLabel(self._bar_title(), minimum=9999)
        t.setObjectName("headerTitle")
        self._title_lbl = t

        # ── البحث السريع ──
        # السؤال الأكثر تكراراً في أي نظام محاسبي: «كم على فلان؟».
        # اسمٌ من أي مكان ← كشف حسابه مباشرةً.
        self.quick = search_combo("🔍 جهة أو حساب…")
        self.quick.setFixedWidth(200)
        self.quick.setMinimumWidth(200)
        self.quick.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                                 QtWidgets.QSizePolicy.Fixed)
        self.quick.setToolTip(
            "اكتب أول حروف الاسم ثم اختر — يفتح كشف الحساب مباشرةً")
        self.quick.activated.connect(self._quick_open)
        try:
            self.quick.lineEdit().returnPressed.connect(self._quick_open)
            # 5.8.5: الاختيار من قائمة الاقتراحات نفسها يفتح الكشف (كان
            # يكتب الاسم في الخانة وحده فيُظنّ أن الكشف لم يظهر)
            self.quick.completer().activated[QtCore.QModelIndex].connect(
                lambda *_: QtCore.QTimer.singleShot(0, self._quick_open))
            # والفهرس يتجدّد عند العودة إلى الخانة — فيظهر فيه الحساب
            # الذي أُضيف بعد فتح البرنامج
            self.quick.lineEdit().installEventFilter(self)
            self.quick.lineEdit().textEdited.connect(self._quick_typed)
        except Exception:
            pass
        # القائمة تُملأ بعد اكتمال الإقلاع فلا تتأخّر النافذة — وبعد اتّضاح
        # النظام فوق البوابة (5.4: 0.7 ث) لا في أثنائه فيتعثّر
        QtCore.QTimer.singleShot(1400, self._load_quick_index)
        # 5.9: رمز المدير — نافذة طلبه لكل تعديلٍ أو حذفٍ حين يقفلهما المدير
        try:
            from services import desk_guard
            from ui.desk_prompt import ask_manager_code
            desk_guard.set_prompt(ask_manager_code)
        except Exception:
            pass
        # 4.52: رابط دليل الموديلات للمدير — إن كان مفعّلاً يعود مع البرنامج
        # (في خيطٍ خلفي: أوامر Tailscale قد تستغرق ثواني)
        QtCore.QTimer.singleShot(3000, self._start_models_link)
        # 5.11: نسخ صور الموديلات المصغّرة (للرابط والطباعة) تُجهَّز في الخلفية
        # بعد الإقلاع — فلا تُصغَّر 250 صورةً لحظة طباعة ورقة الصور
        QtCore.QTimer.singleShot(20000, self._warm_photos)
        # 5.11.7: البرنامج يعمل ⇒ إقلاعه ناجح — يُصفَّر عدّاد محاولات التحديث
        # دورياً، فلا تتراكم محاولاتٌ لم تكن إقلاعاً (فتحٌ ثانٍ وهو يعمل)
        self._boot_ok_timer = QtCore.QTimer(self)
        self._boot_ok_timer.timeout.connect(self._boot_ok)
        self._boot_ok_timer.start(60000)
        QtCore.QTimer.singleShot(1500, self._boot_ok)
        # وبعد تحديثٍ: تأكيدٌ صغير بالإصدار الجديد
        QtCore.QTimer.singleShot(2500, self._announce_version)
        QtCore.QTimer.singleShot(1200, self._say_recovered)
        # 5.7.1: إن كانت حماية المخزون موقوفةً مؤقتاً — تنبيهٌ واضح عند الدخول
        QtCore.QTimer.singleShot(2200, self._warn_guard_off)
        # 5.11.19: العملاء المتأخرون في السداد — تنبيهٌ مرةً في اليوم
        QtCore.QTimer.singleShot(6000, self._warn_late_payers)

        # ── عيار المصنع ──
        # وحدة القراءة والكتابة في النظام كله. التخزين يبقى بمكافئ 18
        # مهما اختير — وهذا ما يجعل الأرصدة قابلة للجمع والمقارنة.
        lbl_karat = QtWidgets.QLabel("العيار:")
        lbl_karat.setObjectName("headerUser")
        self.karat_box = kit.ComboBox()
        self.karat_box.setObjectName("karatBox")
        self.karat_box.setFixedWidth(96)
        self.karat_box.setToolTip(
            "وحدة عرض وإدخال الأوزان في كل شاشات النظام.\n"
            "القيد يُخزَّن بمكافئ عيار 18 دائماً — لا تتغيّر البيانات.")
        for _k in kv.KARATS:
            self.karat_box.addItem(f"عيار {_k}", _k)
        _idx = self.karat_box.findData(kv.active())
        if _idx >= 0:
            self.karat_box.setCurrentIndex(_idx)
        self.karat_box.currentIndexChanged.connect(self._change_karat)

        u = ElidedLabel(self._user_label(), minimum=9999)
        u.setObjectName("headerUser")
        self._hdr_user = u

        # ── الأدوات ──
        # نصوص قصيرة وشرحها في التلميح: الشريط أداةٌ لا صفحة شرح.
        # زر «عرض» يجمع ما كان مبعثراً: المظهر ومقاس الخط والبحث
        # الموحّد وإعادة ترتيب القائمة. الشريط أداةٌ لا لوحة أزرار،
        # وكل زرٍّ يُضاف إليه يُضيّق ما قبله.
        btn_view = self._view_menu_button()
        btn_update = kit.PushButton("⬆ تحديث")
        btn_update.setToolTip(
            "تحقّق من التحديثات عبر الإنترنت، أو ثبّت حزمة محفوظة")
        btn_update.clicked.connect(self.do_update)
        self.btn_update = btn_update
        # 5.12.34: «📤 نشر» — لنسخة المدير العام وحدها (فيها مفتاح الخدمة):
        # يرفع ملف التحديث الذي جرّبه على جهازه لكل المصانع
        btn_pub = QtWidgets.QToolButton()
        btn_pub.setText("📤 نشر")
        btn_pub.setToolTip("نشر التحديث لكل المشتركين — اختر ملف التحديث الذي "
                           "ثبّته على هذا الجهاز وجرّبته. والسهم: رابط "
                           "البرنامج لعميل جديد")
        btn_pub.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
        btn_pub.clicked.connect(self.do_publish_update)
        # 5.12.37: ملف تثبيتٍ واحد لعميلٍ جديد — بإعدادات الاتصال العامة
        m_pub = QtWidgets.QMenu(btn_pub)
        m_pub.addAction("📤 نشر التحديث لكل المشتركين").triggered.connect(
            self.do_publish_update)
        # 5.12.105: ملفٌّ صغير يُلصق في واتساب (والرابط من داخل نافذته)
        m_pub.addAction("💬 إرسال البرنامج لعميل جديد (واتساب)…"
                        ).triggered.connect(self.do_customer_file)
        m_pub.addAction("📦 ملف تثبيت كامل لعميل جديد (فلاشة)…"
                        ).triggered.connect(self.do_customer_setup)
        btn_pub.setMenu(m_pub)
        self.btn_publish = btn_pub
        # 5.12.103: لحساب المدير العام وحده — ولو كان المفتاح محفوظاً على هذا
        # الجهاز ودخل عليه حساب عميل لا يظهر (كان يظهر بوجود المفتاح)
        # 5.12.85: الإخفاء وحده هنا — `setVisible(True)` على زرٍّ بلا أبٍ بعد
        # يُظهره **نافذةً مستقلة** لحظةً قبل أن يوضع في الشريط (الوميض الذي
        # يُرى بعد الدخول). يظهر تلقائياً حين يُضاف إلى الشريط
        if not self.is_super:
            btn_pub.hide()
        # «💾 نسخة»: الضغط ينسخ الآن، وسهمه يفتح النسخ والاسترجاع.
        # البيانات على الجهاز وحده (لا سحابة 4.29)، فالاسترجاع لكل
        # مستخدمٍ على جهازه لا للمدير وحده.
        btn_backup = QtWidgets.QToolButton()
        btn_backup.setText("💾 نسخة")
        btn_backup.setToolTip("نسخة احتياطية الآن — والسهم: آخر 20 نسخة "
                              "واسترجاع أيٍّ منها")
        btn_backup.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
        btn_backup.clicked.connect(self.do_backup)
        m_bk = QtWidgets.QMenu(btn_backup)
        m_bk.addAction("💾 نسخة احتياطية الآن").triggered.connect(
            self.do_backup)
        m_bk.addAction("♻ النسخ الاحتياطية والاسترجاع…").triggered.connect(
            self.open_backups)
        # 5.12.37: نسخةٌ حيّة على الفلاشة تُفتح على أي جهاز
        m_bk.addSeparator()
        m_bk.addAction("🛡 نسخة الفلاشة التلقائية…").triggered.connect(
            self.open_usb_mirror)
        m_bk.addAction("♻ استعادة من فلاشة أو قرص…").triggered.connect(
            self.open_usb_restore)
        btn_backup.setMenu(m_bk)
        self._backup_menu = m_bk
        # ══ 5.12.33: فحص التحديثات كل ساعة (بموافقة المدير) ══
        # كان موقوفاً منذ 4.29. الآن يقرأ البرنامج رقم آخر إصدارٍ منشور
        # كل ساعة — لا يرسل شيئاً من بيانات المصنع — فإن وُجد أحدث ظهر
        # شريط «يتوفّر تحديث جديد» وإشعار ويندوز وتلوّن هذا الزر، ويبقى
        # يذكّر حتى يُحدَّث. والتثبيت بضغطة المستخدم وحدها.
        for b in (btn_view, btn_update, btn_pub, btn_backup):
            b.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                            QtWidgets.QSizePolicy.Fixed)

        h.addWidget(t)
        h.addWidget(self.quick)
        h.addStretch(1)                  # الفراغ يفصل الهوية عن الأدوات
        h.addWidget(u)
        h.addSpacing(8)
        h.addWidget(lbl_karat)
        h.addWidget(self.karat_box)
        h.addSpacing(4)
        h.addWidget(self._year_button())
        h.addSpacing(4)
        h.addWidget(btn_view)
        h.addWidget(btn_update)
        h.addWidget(btn_pub)
        h.addWidget(btn_backup)
        # 5.12.97: يضيق مع النافذة (لوحيٌّ يُمسك طولياً) ولا يفرض عرضه عليها
        from ui.widgets.bar_fit import HeaderFit
        self._header_fit = HeaderFit(
            header, self.quick,
            ((u, self._user_label, self._user_short), lbl_karat, u, t),
            (btn_view, btn_update, btn_pub, btn_backup))

        # ── شريط الأوامر الموحّد ──
        # اختصارٌ واحد من أي شاشة، ومن أي حقل — فلا يحتاج المستخدم
        # إلى إغلاق ما هو فيه ليبحث عن شيء.
        for seq in ("Ctrl+K", "Ctrl+Space"):
            sc = QtWidgets.QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(QtCore.Qt.ApplicationShortcut)
            sc.activated.connect(self.open_palette)
        # اختصاراتٌ حديثة موحّدة في كل الشاشات — قائمتها كاملةً بـF1
        for seq, fn in (("Ctrl+F", self.search_table),
                        ("F5", self.refresh_screen),
                        ("Ctrl+Shift+E", self.export_table),
                        ("F1", self.show_shortcuts)):
            sc = QtWidgets.QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(QtCore.Qt.WindowShortcut)
            sc.activated.connect(fn)

        # الشريط الفرعي: عنوان الشاشة الحالية وزر إغلاقها. يُبنى قبل
        # الشريط الجانبي لأن switch() تستخدم self.crumb و self.btn_close.
        self.crumb = QtWidgets.QLabel(config.COMPANY_NAME)
        self.crumb.setObjectName("crumb")
        # «رجوع» لا «إغلاق» (4.54): يعود إلى الشاشة التي جاء منها كما
        # تركها — كشفُ الحساب بحسابه بعد تعديل فاتورةٍ منه — لا إلى
        # الرئيسية ثم دخولٍ من جديد. ومن شاشةٍ فُتحت من القائمة يعود
        # إلى الرئيسية.
        self._history = []
        self.btn_close = kit.PushButton("→  رجوع")
        self.btn_close.setObjectName("closeBtn")
        self.btn_close.clicked.connect(self._close_screen)
        for _seq in ("Alt+Left", "Alt+Right"):
            _sc = QtWidgets.QShortcut(QtGui.QKeySequence(_seq), self)
            _sc.setContext(QtCore.Qt.WindowShortcut)
            _sc.activated.connect(self._back_shortcut)
        self.btn_close.setVisible(False)
        subbar = QtWidgets.QFrame()
        subbar.setObjectName("subbar")
        self._subbar = subbar
        # الشريط الفرعي لا يفرض عرضاً على النافذة أبداً: ما زاد عن
        # عرضها يُضغط داخله بدل أن تتّسع النافذة خارج الشاشة
        subbar.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                             QtWidgets.QSizePolicy.Fixed)
        sv = QtWidgets.QVBoxLayout(subbar)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)
        sb = QtWidgets.QHBoxLayout()
        sb.setContentsMargins(16, 7, 16, 7)
        sb.setSpacing(10)
        sv.addLayout(sb)
        # ══ رأس الصفحة (5.1) ══
        # «☰» يفتح القائمة من داخل أي شاشة (Ctrl+B) دون الرجوع للرئيسية،
        # ثم أيقونة الشاشة، ثم مسارها (الرئيسية ‹ القسم) صغيراً فوق عنوانها
        # الكبير — فيُعرف المكان من نظرة.
        self.btn_nav = QtWidgets.QToolButton()
        self.btn_nav.setObjectName("navToggle")
        self.btn_nav.setText("☰")
        self.btn_nav.setCheckable(True)
        self.btn_nav.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn_nav.setToolTip("القائمة — تنقّلٌ إلى أي شاشة من هنا (Ctrl+B)")
        self.btn_nav.toggled.connect(self._toggle_nav)
        self.btn_nav.setVisible(False)
        _sc_nav = QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+B"), self)
        _sc_nav.setContext(QtCore.Qt.WindowShortcut)
        _sc_nav.activated.connect(
            lambda: self.btn_nav.isVisible() and self.btn_nav.toggle())
        self.page_icon = QtWidgets.QLabel()
        self.page_icon.setObjectName("pageIcon")
        self.page_icon.setVisible(False)
        self.page_path = QtWidgets.QLabel("")
        self.page_path.setObjectName("pagePath")
        self.page_path.setVisible(False)
        title_box = QtWidgets.QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(0)
        title_box.addWidget(self.page_path)
        title_box.addWidget(self.crumb)
        sb.addWidget(self.btn_nav)
        # 5.12.146: لوحة اسم الشاشة الفنية — مكان الأيقونة والاسم حين
        # تُختار «فنية» من «⚙ عرض»، ومخفيّةٌ في «عادية»
        from ui.widgets.title_plaque import TitlePlaque
        self.title_plaque = TitlePlaque(self.crumb, self.page_path)
        self.title_plaque.setVisible(False)
        sb.addWidget(self.title_plaque)
        self._sub_row = sb
        sb.addWidget(self.page_icon)
        sb.addLayout(title_box)
        # 5.12.50: أزرارٌ تخصّ الشاشة بجوار اسمها (وجها «دليل · صور» في
        # دليل الموديلات) — من `title_widgets()` في الشاشة نفسها
        self.title_tools = QtWidgets.QWidget()
        self.title_tools.setObjectName("titleTools")
        # على سطح الرأس نفسه — لا مربّعٌ رماديّ خلف الأزرار
        self.title_tools.setStyleSheet("#titleTools{background:transparent;}")
        self._title_lay = QtWidgets.QHBoxLayout(self.title_tools)
        self._title_lay.setContentsMargins(10, 0, 0, 0)
        self._title_lay.setSpacing(6)
        self.title_tools.setVisible(False)
        sb.addWidget(self.title_tools)
        # 5.2.2: شارة العملية بجانب العنوان — «فاتورة بيع» خضراء، «مرتجع بيع» حمراء
        # 5.12.145: وفي «فنية» لوحةٌ فاتحة بلونها وسهمٌ مرسوم (`art_strip`)
        from ui.widgets.art_strip import ToneBadge
        self.tone_badge = ToneBadge()
        self.tone_badge.setObjectName("toneBadge")
        self.tone_badge.setVisible(False)
        sb.addWidget(self.tone_badge)
        # «ⓘ» — شرح الشاشة المطويّ، يظهر عند الطلب لا فوق الجدول
        self.btn_notes = QtWidgets.QToolButton()
        self.btn_notes.setObjectName("notesBtn")
        self.btn_notes.setText("ⓘ")
        self.btn_notes.setAutoRaise(True)
        self.btn_notes.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn_notes.clicked.connect(self.show_screen_notes)
        self.btn_notes.setVisible(False)
        sb.addWidget(self.btn_notes)
        sb.addStretch(1)
        # مساحة أدوات تخصّ الشاشة الحالية: تضع كل شاشة أزرارها العامة
        # هنا بجوار «إغلاق الشاشة» بدل ازدحام مساحة العمل بها.
        self.screen_tools = QtWidgets.QWidget()
        self.screen_tools.setObjectName("screenTools")
        self.screen_tools.setStyleSheet(
            "#screenTools{background:transparent;}")
        self._tools_lay = QtWidgets.QHBoxLayout(self.screen_tools)
        self._tools_lay.setContentsMargins(0, 0, 0, 0)
        self._tools_lay.setSpacing(6)
        sb.addWidget(self.screen_tools)
        # أقسام الشاشة (إصدار فاتورة · المعلّقات…) بجانب «رجوع» (5.1.3)
        self.page_tabs = QtWidgets.QWidget()
        self._ptabs_lay = QtWidgets.QHBoxLayout(self.page_tabs)
        self._ptabs_lay.setContentsMargins(0, 0, 0, 0)
        self._ptabs_lay.setSpacing(0)
        # الشريط على سطح الرأس نفسه — بلا لونٍ خلفه (لا لون جديد)
        self.page_tabs.setStyleSheet("QWidget { background: transparent; }")
        self.page_tabs.setVisible(False)
        self._page_sec = None
        sb.addWidget(self.page_tabs)
        sb.addWidget(self.btn_close)
        # سعر الذهب: شريطٌ أفقي في أقصى يسار الشريط الفرعي — تحت أزرار
        # «عرض» و«تحديث» — لا لوحةً تأكل من طول الشريط الجانبي
        self.gold_bar = GoldPriceBar()
        sb.addSpacing(8)
        sb.addWidget(self.gold_bar)
        # 5.12.97: على شاشةٍ ضيّقة تنزل أدوات الشاشة وأقسامها إلى سطرٍ ثانٍ
        # كاملةً — لا معصورةً حتى لا تُقرأ. والشاشة الواسعة سطرٌ واحد كما كانت
        row2 = QtWidgets.QWidget()
        row2.setObjectName("subbarRow2")
        row2.setStyleSheet("#subbarRow2{background:transparent;}")
        r2 = QtWidgets.QHBoxLayout(row2)
        r2.setContentsMargins(16, 0, 16, 7)
        r2.setSpacing(10)
        r2.addStretch(1)
        sv.addWidget(row2)
        from ui.widgets.bar_fit import SubbarFit
        self._subbar_fit = SubbarFit(
            subbar, sb, row2,
            [(self.screen_tools, lambda: sb.indexOf(self.btn_close)),
             (self.page_tabs, lambda: sb.indexOf(self.btn_close))],
            self.btn_close, self.title_plaque)

        # شاشة الترحيب (الفهرس 0): مساحة يتوسّطها شعار المصنع. جُرّبت
        # مكانها شاشةُ أرقامٍ حيّة فلم تُرَد — والشعار أوضح وأسرع،
        # والأرقام لها شاشاتها (الإغلاق اليومي · لوحة التحكم).
        self.welcome = WelcomeScreen(user)
        self.welcome.on_step = self._start_step     # 5.12: قائمة الانطلاق

        # أبٌ منذ اللحظة الأولى: widget بلا أبٍ يصير **نافذةً مستقلة**
        # بمجرّد إظهاره، فيومض على الشاشة قبل أن يُضمّ إلى مكانه.
        self.sidebar = QtWidgets.QTreeWidget(self)
        # قائمة ديناميكية: سحب وإفلات لإعادة الترتيب والتجميع،
        # وإعادة تسمية بالنقر المزدوج — تُحفظ في ملف إعدادات محلي.
        self.sidebar.setDragDropMode(
            QtWidgets.QAbstractItemView.InternalMove)
        self.sidebar.setDefaultDropAction(QtCore.Qt.MoveAction)
        self.sidebar.setSelectionMode(
            QtWidgets.QAbstractItemView.SingleSelection)
        self.sidebar.setEditTriggers(
            QtWidgets.QAbstractItemView.DoubleClicked
            | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setHeaderHidden(True)
        self.sidebar.setIndentation(14)
        # سهمٌ ذهبيٌّ بارز بجانب كل مجموعةٍ تحتها شاشات (◂ مطويّة · ▾ مفتوحة)
        try:
            from ui.widgets import nav_arrow
            nav_arrow.install(self.sidebar)
        except Exception:
            pass
        self.stack = QtWidgets.QStackedWidget()
        # اسمٌ يعرف به مرشّح فقرات الشرح أن الملصق داخل شاشة لا حوار
        self.stack.setObjectName("screenHost")
        self._current_row = 0
        self.screens = [self.welcome]     # Index 0 = شاشة الترحيب
        self.stack.addWidget(self.welcome)
        self._items = {}
        # مفتاح ثابت لكل شاشة = اسمها الافتراضي في القائمة. الفهرس
        # الرقمي يتغيّر مع كل إضافة شاشة، فحفظ الترتيب به يفتح شاشةً
        # غير المقصودة بعد أي تحديث. الاسم الافتراضي لا يتغيّر.
        self._screen_keys = {}
        # 5.12.9: المكان الأصلي لكل بند (مجموعته وترتيبه) — «مكانها الأصلي»
        self._nav_default = {}
        _order = 0
        for group_name, items in groups:
            parent = None
            if group_name:
                _order += 1
                self._nav_default[f"::group::{group_name}"] = (None, _order)
                parent = QtWidgets.QTreeWidgetItem(self.sidebar, [group_name])
                parent.setData(0, QtCore.Qt.UserRole, -1)
                parent.setData(0, NAV_KEY_ROLE, f"::group::{group_name}")
                parent.setFlags(parent.flags() | QtCore.Qt.ItemIsEditable)
                f = parent.font(0)
                f.setBold(True)
                parent.setFont(0, f)
            for name, w in items:
                _order += 1
                self._nav_default[name] = (group_name or None, _order)
                idx = len(self.screens)
                node = (QtWidgets.QTreeWidgetItem(parent, [name]) if parent
                        else QtWidgets.QTreeWidgetItem(self.sidebar, [name]))
                node.setData(0, QtCore.Qt.UserRole, idx)
                node.setData(0, NAV_KEY_ROLE, name)
                self._screen_keys[idx] = name
                node.setFlags(node.flags() | QtCore.Qt.ItemIsEditable)
                self.screens.append(w)
                self.stack.addWidget(self._scrollable(w))
                self._items[w] = node
            if parent:
                parent.setExpanded(False)
        self.sidebar.itemClicked.connect(self._nav_clicked)
        # 5.12.9: النافذة الجانبية تعيد البند إلى مكانه الأصلي بهذه
        self.sidebar._nav_home = self._nav_restore_place
        self.sidebar._nav_is_home = self._nav_at_home
        # 5.6.0: النقر الأيمن على بندٍ يرتّبه بأوامر صريحة (أعلى · أسفل ·
        # داخل التي فوقها · إخراجها · إعادة تسمية) — السحب وحده كان يلتبس
        self.sidebar.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.sidebar.customContextMenuRequested.connect(self._nav_context)
        # الحفظ عند كل تغيير: إعادة تسمية · طيّ · **وسحب وإفلات**
        self.sidebar.itemChanged.connect(lambda *_: self._save_nav_layout())
        try:
            _m = self.sidebar.model()
            for _sig in ("rowsMoved", "rowsInserted", "rowsRemoved"):
                getattr(_m, _sig).connect(
                    lambda *_: self._schedule_nav_save())
        except Exception:
            pass          # بيئة بلا نموذج حقيقي
        self.sidebar.model().rowsMoved.connect(
            lambda *_: self._save_nav_layout())
        self._restore_nav_layout()
        self._add_sub_screens(user)
        self._apply_plan_screens()
        self._name_plan_screens()
        self._add_nav_subs()
        self._apply_nav_icons()
        # 5.12.7: شاشات المجموعات في نافذةٍ جانبية — لا مفتوحةً تحتها
        try:
            from ui.widgets import nav_arrow as _na
            _na.collapse_all(self.sidebar)
        except Exception:
            pass
        self._items[self.welcome] = None
        self.switch(0)

        # الشريط الجانبي ثابت على اليمين دائماً (RTL يضعه يميناً)،
        # كاملاً إلى أسفل النافذة — شجرة التنقل وحدها.
        from ui.widgets import nav_width
        self.side_panel = nav_width.NavPanel(self)
        sp = QtWidgets.QVBoxLayout(self.side_panel)
        sp.setContentsMargins(0, 0, 0, 0)
        sp.setSpacing(0)
        sp.addWidget(self.sidebar, 1)
        # 5.12.127: العرض بقدر أطول اسمٍ في القائمة — لا يُقصّ «العملاء —
        # المبيعات والسداد»
        nav_width.install(self.sidebar, self.side_panel)
        # الحالة المحفوظة من `switch` أثناء التهيئة تُطبَّق الآن
        self.side_panel.setVisible(getattr(self, "_panel_visible", True))

        body = QtWidgets.QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.side_panel)
        body.addWidget(self.stack, 1)
        central = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(header)
        # 5.12.99: «⬆ تحديث جديد» بندٌ في الشريط السفلي (`_build_status_bar`)
        # — لا شريطٌ هنا يدفع الشاشة كلها إلى أسفل حين يظهر
        from ui.widgets.update_banner import UpdateBanner
        self.update_banner = UpdateBanner(self._update_from_banner)
        v.addWidget(subbar)
        v.addLayout(body, 1)
        self.setCentralWidget(central)
        # أوراق مكوّنات الواجهة الحديثة على حاوية الشاشات مرةً واحدة — لا
        # على كل زرٍّ وخانة (4.71: فتح الشاشات أسرع). بعد أن استقرّت الحاوية
        # في مكانها: حاويةٌ لها ورقة تُعاد أوراقُ كل ما فيها مع كل نقلٍ لها
        kit.install_root(self.stack)
        self._build_status_bar()
        self._start_account_guard()
        self._start_update_watch()

    # ══════════ دخولُ الواجهة ══════════
    def play_entrance(self):
        """بعد البوابة: يبدأ تجهيز الشاشات الأكثر استعمالاً في الفراغ (4.97).

        5.11.9: **لا تحريك لمواضع القائمة والشاشة بعد الآن.** كانت القائمة
        الجانبية والشاشة تُزاحان باليد (`move`) في حركة الوصول، وهما داخل
        تخطيط النافذة: إن تغيّر حجم النافذة أثناء الحركة (تكبيرها وهي تظهر)
        بقيتا في موضعٍ قديم فوق غيرهما — «تداخلت الشاشات فجأة». الوصول الآن
        بتمازج النافذة وحده، ثم يُعاد ترتيب التخطيط مرّتين للاطمئنان.
        وإن لم يكتمل التمازج (بطاقة عرضٍ لا تدعم الشفافية) تُظهر النافذة
        كاملةً فلا تبقى شفّافةً بعد إغلاق البوابة."""
        self._start_prebuild()
        QtCore.QTimer.singleShot(0, self._settle)
        QtCore.QTimer.singleShot(900, self._settle)
        QtCore.QTimer.singleShot(1500, self._ensure_visible)
        QtCore.QTimer.singleShot(3200, self._ensure_visible)

    def _settle(self):
        """يُعيد كل شيء إلى مكانه من التخطيط نفسه — لا من موضعٍ محفوظ."""
        try:
            for w in (self.centralWidget(), getattr(self, "side_panel", None),
                      getattr(self, "stack", None)):
                lay = w.layout() if w is not None else None
                if lay is not None:
                    lay.invalidate()
                    lay.activate()
            cw = self.centralWidget()
            if cw is not None and cw.layout() is not None:
                cw.layout().setGeometry(cw.rect())
        except Exception:
            pass

    def _ensure_visible(self):
        """النافذة ظاهرةٌ تماماً وفي المقدّمة — ولو لم تكتمل حركة الظهور."""
        try:
            if self.windowOpacity() < 0.99:
                self.setWindowOpacity(1.0)
            if not self.isVisible():
                self.showMaximized()
            if self.isMinimized():
                self.showMaximized()
            self._settle()
        except Exception:
            pass

    # ══════════ تخصيص القائمة الجانبية ══════════
    def _nav_layout_path(self):
        """مسار ملف الترتيب — **داخل مجلد المصنع النشط**.

        كان يُحفظ في مجلد التطبيق الثابت، فيضيع عند تحديث النسخة أو
        يختلط بين المصانع. الآن بجوار قاعدة بيانات المصنع نفسه.
        """
        try:
            from services.tenant_db import shared_dir
            return shared_dir() / "nav_layout.json"
        except Exception:
            return config.BASE_DIR / "data" / "nav_layout.json"

    def _iter_nav(self, parent=None):
        """يمرّ على كل عناصر الشجرة (الأب ثم أبناؤه)."""
        if parent is None:
            for i in range(self.sidebar.topLevelItemCount()):
                yield self.sidebar.topLevelItem(i), None
                yield from self._iter_nav(self.sidebar.topLevelItem(i))
        else:
            for i in range(parent.childCount()):
                yield parent.child(i), parent
                yield from self._iter_nav(parent.child(i))

    def _nav_node(self, item):
        return {
            "idx": item.data(0, QtCore.Qt.UserRole),
            "key": item.data(0, NAV_KEY_ROLE) or "",
            # اسم القسم الوحيد (الخطة) ليس تسميةً من المستخدم — لا يُحفظ
            "text": (item.data(0, NAV_KEY_ROLE)
                     if item.data(0, NAV_PLAN_ROLE)
                     and item.data(0, NAV_PLAN_ROLE) == item.text(0)
                     else item.text(0)),
            "expanded": item.isExpanded(),
            # أقسام الشاشة تُبنى من `NAV_SUBS` كل مرة — لا تُحفظ
            "children": [self._nav_node(item.child(i))
                         for i in range(item.childCount())
                         if not item.child(i).data(0, NAV_SUB_ROLE)],
        }

    def _schedule_nav_save(self):
        """يؤجّل الحفظ قليلاً: السحب يُطلق عدة أحداث متتالية."""
        try:
            t = getattr(self, "_nav_save_timer", None)
            if t is None:
                t = QtCore.QTimer(self)
                t.setSingleShot(True)
                t.setInterval(250)
                t.timeout.connect(self._save_nav_layout)
                self._nav_save_timer = t
            t.start()
        except Exception:
            self._save_nav_layout()

    def _save_nav_layout(self):
        """يحفظ الترتيب والأسماء والتجميع في ملف JSON محلي."""
        if getattr(self, "_nav_loading", False):
            return
        try:
            data = {
                "version": NAV_VERSION,
                "nodes": [self._nav_node(self.sidebar.topLevelItem(i))
                          for i in range(self.sidebar.topLevelItemCount())],
            }
            path = self._nav_layout_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            safefile.write_json(path, data, indent=2, keep=True)
        except Exception:
            pass          # تخصيص الواجهة لا يعطّل النظام أبداً

    def _restore_nav_layout(self):
        """يعيد بناء الشجرة من ملف الإعدادات إن وُجد.

        **الخلل الذي عُولج هنا**: الملف كان يُطابَق بالفهرس الرقمي
        للشاشة. والفهرس ترتيبٌ لا هوية: إضافة شاشة واحدة في وسط
        القائمة تُزيح كل ما بعدها، فيصير البند المحفوظ يشير إلى جارته
        — «المبيعات» تفتح «التوريد»، وتتكرر بنود، وتختفي أخرى.

        العلاج: مفتاح ثابت لكل شاشة هو اسمها الافتراضي، يُحفظ مع
        البند ويُطابَق به أولاً. ثم الاسم المعروض (للملفات القديمة
        التي لا مفتاح فيها). **ولا يُطابَق بالفهرس إطلاقاً** — فهو
        أصل الخلل. البند الذي لا يُطابق يُسقَط، وشاشته تُلحق في
        نهاية القائمة باسمها الافتراضي، فتُصلح القائمة نفسها بنفسها
        عند أول فتح.
        """
        path = self._nav_layout_path()
        if not path.exists():
            return
        try:
            saved = json.loads(safefile.read_text(path))
        except Exception:
            return
        # ترتيبٌ محفوظ بإصدارٍ أقدم: يُهمل مرةً واحدة ليظهر الترتيب
        # المعتمد الجديد كاملاً. وبدون ذلك تبقى الأسماء القديمة فوق
        # والشاشات المعاد تسميتها ملحقةً في الذيل.
        if not isinstance(saved, dict) or saved.get("version") != NAV_VERSION:
            try:
                path.unlink()
            except Exception:
                pass
            return
        saved = saved.get("nodes") or []
        if not saved:
            return
        # خريطة الفهرس ← نص افتراضي لكل عنصر حالي
        current = {}
        for item, _ in self._iter_nav():
            idx = item.data(0, QtCore.Qt.UserRole)
            if idx is not None and idx >= 0:
                current[idx] = item.text(0)
        if not current:
            return

        self._nav_loading = True
        try:
            used = set()
            keys = getattr(self, "_screen_keys", {})
            by_key = {k: i for i, k in keys.items()}
            by_text = {}
            for i, t in current.items():
                by_text.setdefault(t, i)

            def build(nodes, parent):
                for n in nodes:
                    idx = n.get("idx")
                    text = n.get("text", "")
                    key = n.get("key") or ""
                    key = NAV_RENAMES.get(key, key)
                    text = NAV_RENAMES.get(text, text)
                    if idx is not None and idx >= 0:
                        # المفتاح الثابت أولاً، ثم الاسم المعروض.
                        real = by_key.get(key)
                        if real is None or real in used:
                            real = by_text.get(text)
                        if real is None or real in used:
                            continue      # لا مطابقة — تُلحق لاحقاً
                        idx = real
                        used.add(idx)
                    it = QtWidgets.QTreeWidgetItem([text])
                    it.setData(0, QtCore.Qt.UserRole,
                               idx if idx is not None else -1)
                    it.setData(0, NAV_KEY_ROLE,
                               keys.get(idx, key) if idx is not None
                               and idx >= 0 else key)
                    it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
                    if parent is None:
                        self.sidebar.addTopLevelItem(it)
                    else:
                        parent.addChild(it)
                    build(n.get("children", []), it)
                    it.setExpanded(bool(n.get("expanded", True)))

            self.sidebar.clear()
            build(saved, None)
            # أي شاشة لم تُطابق (جديدة أو ضاع بندها) تُلحق في النهاية
            # باسمها الافتراضي — فلا تختفي شاشة من القائمة أبداً.
            # (4.79) وشاشةٌ جديدة تُوضع بعد جارتها في الترتيب الافتراضي
            # إن وُجدت — «مجموعات العملاء» بعد «العملاء — المبيعات
            # والسداد» لا في ذيل القائمة
            placed = {}
            for item, _ in self._iter_nav():
                i0 = item.data(0, QtCore.Qt.UserRole)
                if i0 is not None and i0 >= 0:
                    placed[i0] = item
            for idx, text in sorted(current.items()):
                if idx in used:
                    continue
                it = QtWidgets.QTreeWidgetItem([text])
                it.setData(0, QtCore.Qt.UserRole, idx)
                it.setData(0, NAV_KEY_ROLE, keys.get(idx, text))
                it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
                prev = placed.get(idx - 1)
                par = prev.parent() if prev is not None else None
                if prev is None:
                    self.sidebar.addTopLevelItem(it)
                elif par is None:
                    self.sidebar.insertTopLevelItem(
                        self.sidebar.indexOfTopLevelItem(prev) + 1, it)
                else:
                    par.insertChild(par.indexOfChild(prev) + 1, it)
                placed[idx] = it
            # إعادة بناء خريطة العناصر
            self._items = {}
            for item, _ in self._iter_nav():
                idx = item.data(0, QtCore.Qt.UserRole)
                if idx is not None and 0 <= idx < len(self.screens):
                    self._items[self.screens[idx]] = item
            # الشاشات المستقلة التي تُفتح من السهم وحده (5.12.21)
            self._items.update(self.__dict__.get("_sub_items", {}))
        finally:
            self._nav_loading = False

    # ══════════ شاشات الاشتراك (5.2.1) ══════════
    def _plan_allows(self, row):
        """هل حددت الإدارة هذه الشاشة ضمن اشتراك الحساب؟"""
        if self.is_super or row <= 0:
            return True
        try:
            from services import plan
            key = getattr(self, "_screen_keys", {}).get(row, "")
            return not key or plan.allowed(key)
        except Exception:
            return True

    def _apply_plan_screens(self):
        """يُخفي من القائمة ما لم تحدده الإدارة — ومجموعةً فرغت كلها."""
        if self.is_super:
            return
        for item, _parent in list(self._iter_nav()):
            idx = item.data(0, QtCore.Qt.UserRole)
            if idx is not None and idx > 0 and not self._plan_allows(idx) \
                    and self._plan_alone(idx) is None:
                item.setHidden(True)
        for item, _parent in list(self._iter_nav()):
            idx = item.data(0, QtCore.Qt.UserRole)
            if (idx is None or idx < 0) and item.childCount() and all(
                    item.child(i).isHidden()
                    for i in range(item.childCount())):
                item.setHidden(True)

    def _plan_alone(self, row):
        """رقم شاشة القسم المستقل إن اختير وحده بلا شاشته — وإلا None."""
        if self.is_super or self._plan_allows(row):
            return None
        from services import plan
        key = getattr(self, "_screen_keys", {}).get(row, "")
        return self.__dict__.get("_sub_screens", {}).get(
            plan.only_section(key))

    def _name_plan_screens(self):
        """شاشةٌ اختير منها قسمٌ واحد تظهر في القائمة باسم القسم (5.12.143)
        — إلا إن سمّاها المستخدم أو المدير باسمٍ آخر."""
        if self.is_super:
            return
        from services import plan
        was, self._nav_loading = getattr(self, "_nav_loading", False), True
        try:
            for item, _parent in self._iter_nav():
                key = item.data(0, NAV_KEY_ROLE) or ""
                name = plan.menu_name(key)
                if name:
                    if item.text(0) == key:
                        item.setText(0, name)
                    item.setData(0, NAV_PLAN_ROLE, name)
        finally:
            self._nav_loading = was

    def _nav_context(self, pos):
        """قائمة ترتيب البند المنقور بالأيمن (5.6.0)."""
        from ui.widgets import nav_tools
        it = self.sidebar.itemAt(pos)
        if it is None or it.data(0, NAV_SUB_ROLE):
            return              # أقسام الشاشة الثابتة لا تُرتَّب
        self.sidebar.setCurrentItem(it)
        idx = it.data(0, QtCore.Qt.UserRole)
        key = it.data(0, NAV_KEY_ROLE) or ""
        group = idx is None or idx < 0
        orig = key.replace("::group::", "") if group else (
            it.data(0, NAV_PLAN_ROLE) or key)

        def movable(x):
            return not x.data(0, NAV_SUB_ROLE)

        def accepts(x):
            return not x.data(0, NAV_SUB_ROLE)

        def run(fn):
            def go():
                if fn():
                    self._schedule_nav_save()
            return go

        def rename():
            return nav_tools.rename(self, it, orig)

        def original():
            if group:
                return False
            it.setText(0, orig)
            return True
        nav_tools.menu(self, self.sidebar, it, [
            ("▲ أعلى", run(lambda: nav_tools.move(self.sidebar, it, -1,
                                                 movable))),
            ("▼ أسفل", run(lambda: nav_tools.move(self.sidebar, it, 1,
                                                 movable))),
            ("⇲ داخل الشاشة التي فوقها",
             run(lambda: nav_tools.indent(self.sidebar, it, accepts))),
            ("⇱ إخراجها مستوى",
             run(lambda: nav_tools.outdent(self.sidebar, it)),
             it.parent() is not None),
            ("⇄ نقل إلى…", lambda: self._nav_move_menu(it)),
            ("↺ مكانها الأصلي", run(lambda: self._nav_restore_place(it)),
             self._nav_home_target(it) is not None
             and not self._nav_at_home(it)),
            None,
            ("✎ إعادة تسمية…", run(rename)),
            ("⟲ الاسم الأصلي", run(original), not group)])

    def _nav_move_menu(self, item):
        """«⇄ نقل إلى…»: قائمة المجموعات والشاشات — النقر ينقل البند داخلها."""
        from ui.widgets import nav_tools
        m = QtWidgets.QMenu(self)
        m.setLayoutDirection(QtCore.Qt.RightToLeft)
        nav_tools.add_move_menu(m, self.sidebar, item,
                                after=self._schedule_nav_save)
        sub = m.actions()[0].menu() if m.actions() else None
        (sub or m).exec_(QtGui.QCursor.pos())

    def _nav_home_target(self, item):
        """(المجموعة الأصلية أو None، ترتيبه الأصلي) — أو None لبندٍ بلا
        مكانٍ معروف (أقسام الشاشة)."""
        key = item.data(0, NAV_KEY_ROLE) or ""
        d = getattr(self, "_nav_default", {}).get(key)
        if d is None:
            return None
        gname, order = d
        if not gname:
            return None, order
        want = f"::group::{gname}"
        for it, _p in self._iter_nav():
            if it.data(0, NAV_KEY_ROLE) == want:
                return it, order
        return None, order

    def _nav_at_home(self, item):
        t = self._nav_home_target(item)
        return t is not None and item.parent() is t[0]

    def _nav_restore_place(self, item):
        """↺ يعيد البند إلى مجموعته الأصلية بترتيبه بين أخواته (5.12.9)."""
        from ui.widgets import nav_tools
        t = self._nav_home_target(item)
        if t is None:
            return False
        target, order = t
        n = (self.sidebar.topLevelItemCount() if target is None
             else target.childCount())
        pos = n
        defaults = getattr(self, "_nav_default", {})
        for i in range(n):
            sib = (self.sidebar.topLevelItem(i) if target is None
                   else target.child(i))
            if sib is item:
                continue
            o = defaults.get(sib.data(0, NAV_KEY_ROLE) or "")
            if o is not None and o[1] > order:
                pos = i
                break
        if item.parent() is target:
            return False
        ok = nav_tools.move_to(self.sidebar, item, target, pos)
        if ok:
            self._schedule_nav_save()
        return ok

    def reset_nav_layout(self):
        """يعيد القائمة لترتيبها الافتراضي (يُحذف ملف التخصيص)."""
        try:
            p = self._nav_layout_path()
            if p.exists():
                p.unlink()
            info(self, "أُعيدت القائمة لترتيبها الافتراضي.\n"
                       "أعد تشغيل النظام لتطبيق ذلك.")
        except Exception as e:
            err(self, e)

    def _add_sub_screens(self, user):
        """شاشاتٌ تُفتح من سهم شاشةٍ أخرى وحده — بلا بندٍ في القائمة
        (5.12.21). «ملخص قسم التصنيع» تحت سهم «الوارد من التصنيع» يفتح
        الملخص **وحده** بشهره، لا شاشة الرواتب بأقسامها الأخرى.

        لكلٍّ عنصرٌ مستقلٌّ خارج الشجرة (أبوه الشاشة التي في سهمها) — منه
        عنوان الصفحة ومسارها «الرئيسية ‹ الوارد من التصنيع»."""
        from ui.mfg_dept_summary_tab import MfgDeptSummaryScreen
        self._sub_screens, self._sub_items, self._sub_heads = {}, {}, []
        defs = (("الوارد من التصنيع", "ملخص قسم التصنيع",
                 Lazy(lambda: MfgDeptSummaryScreen(user),
                      "ملخص قسم التصنيع")),)
        for parent_name, name, w in defs:
            idx = len(self.screens)
            head = QtWidgets.QTreeWidgetItem([parent_name])
            node = QtWidgets.QTreeWidgetItem(head, [name])
            node.setData(0, NAV_KEY_ROLE, name)
            node.setData(0, QtCore.Qt.UserRole, idx)
            self._sub_heads.append(head)          # يبقى حيّاً بلا شجرة
            self._screen_keys[idx] = name
            self.screens.append(w)
            self.stack.addWidget(self._scrollable(w))
            self._items[w] = node
            self._sub_items[w] = node
            self._sub_screens[name] = idx

    def _add_nav_subs(self):
        """أقسام الشاشات التي في داخلها شاشات — تحتها في القائمة، مطويّةً
        افتراضاً، والسهم الذهبي بجانب الشاشة يُظهرها (5.2.4)."""
        flags = QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        for item, _parent in list(self._iter_nav()):
            idx = item.data(0, QtCore.Qt.UserRole)
            if idx is None or idx < 0 or item.data(0, NAV_SUB_ROLE):
                continue
            key = item.data(0, NAV_KEY_ROLE) or ""
            subs = NAV_SUBS.get(key)
            if subs and not self.is_super:
                from services import plan
                subs = plan.nav_subs(key)     # 5.12.102: ما اختاره المدير
                if plan.only_section(key):    # قسمٌ واحد: البند نفسه هو
                    subs = ()
            if not subs:
                continue
            open_ = item.isExpanded()
            for label in subs:
                ch = QtWidgets.QTreeWidgetItem([label])
                ch.setData(0, NAV_SUB_ROLE, (key, label))
                ch.setData(0, NAV_KEY_ROLE, f"::sub::{label}")
                ch.setFlags(flags)
                ch.setToolTip(0, f"{key} ← {label}")
                f = ch.font(0)
                f.setBold(False)
                ch.setFont(0, f)
                item.addChild(ch)
            item.setExpanded(bool(open_))

    def _open_inner(self, widget, label):
        """يفتح قسماً باسمه داخل شاشة: بدالتها إن كانت لها، وإلا بالتبويب
        الذي يحمل الاسم نفسه."""
        w = getattr(widget, "real", widget)
        for m in ("open_section", "open_tab"):
            fn = getattr(w, m, None)
            if callable(fn):
                fn(label)
                return
        for tw in w.findChildren(QtWidgets.QTabWidget):
            for i in range(tw.count()):
                if tw.tabText(i) == label:
                    tw.setCurrentIndex(i)
                    return

    def _nav_clicked(self, item, _col=0):
        """نقرة على بندٍ في القائمة (5.2.9): عنوان المجموعة يُفتح/يُطوى
        فوراً، والشاشة تُفتح بعد أن تُعالَج النقرات المتراكمة — فالنقرات
        السريعة المتتالية تفتح **آخر** شاشةٍ نُقرت وحدها.

        كانت كل نقرةٍ تبني شاشتها وتقرأ بياناتها كاملةً قبل أن تُرى النقرة
        التالية: خمس نقراتٍ سريعة = خمس شاشاتٍ تُبنى واحدةً بعد أخرى والنافذة
        بيضاء «لا تستجيب» حتى تنتهي، ثم تستقرّ على الأخيرة على أي حال."""
        try:
            idx = item.data(0, QtCore.Qt.UserRole)
            sub = item.data(0, NAV_SUB_ROLE)
        except RuntimeError:
            return
        if not sub and (idx is None or idx < 0):
            return self._nav_now(item, _col)
        self._nav_pending = item
        t = self.__dict__.get("_nav_timer")
        if t is None:
            t = QtCore.QTimer(self)
            t.setSingleShot(True)
            t.setInterval(0)
            t.timeout.connect(self._nav_go)
            self._nav_timer = t
        t.start()

    def _nav_go(self):
        item = self.__dict__.pop("_nav_pending", None)
        if item is None:
            return
        try:
            self._nav_now(item)
        except RuntimeError:
            pass                      # القائمة أُعيد بناؤها قبل التنفيذ

    def _nav_now(self, item, _col=0):
        sub = item.data(0, NAV_SUB_ROLE)
        if sub:
            # قسمٌ يفتح شاشته المستقلة وحدها (5.12.21)
            alone = NAV_SUB_SCREENS.get(sub[1])
            row = self.__dict__.get("_sub_screens", {}).get(alone) \
                if alone else None
            if row is not None:
                self.switch(row)
                return
            par = item.parent()
            idx = par.data(0, QtCore.Qt.UserRole) if par is not None else None
            if idx is None or idx < 0:
                return
            self.switch(idx)
            if self._current_row == idx:
                try:
                    self._open_inner(self.screens[idx], sub[1])
                except Exception:
                    pass
            return
        idx = item.data(0, QtCore.Qt.UserRole)
        if idx is None or idx < 0:
            # عنوان مجموعة (5.12.7): نافذة شاشاتها على يسار القائمة — لا
            # تحته في القائمة
            try:
                from ui.widgets import nav_flyout
                nav_flyout.open_for(self.sidebar, item)
            except Exception:
                pass
            return
        alone = self._plan_alone(idx)
        self.switch(idx if alone is None else alone)

    def _scrollable(self, widget):
        """يغلّف الشاشة بمنطقة تمرير عمودية حتى لا تُقصّ الأزرار السفلية
        (الترحيل/الحفظ) خارج حدود الشاشة على الدقّات المنخفضة."""
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        area.setWidget(widget)
        # ══ النافذة لا تتمدّد لتُرضي شاشةً عريضة ══
        # منطقة التمرير تُورّث أدنى عرضٍ تطلبه الشاشة داخلها، فشاشة
        # ذات جدول كثير الأعمدة كانت تدفع النافذة لتتّسع أفقياً —
        # فيضطر المستخدم لتصغيرها يدوياً بعد كل فتح. الحد الأدنى هنا
        # صغير صريح: الشاشة الأعرض تُمرَّر أفقياً داخل إطارها، والنافذة
        # تبقى بحجمها الذي اختاره المستخدم.
        area.setMinimumWidth(360)
        area.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                           QtWidgets.QSizePolicy.Expanding)
        return area

    # عدد الشاشات التي تبقى حيّةً خلف الحالية — حدٌّ صغير: «شاشة واحدة
    # حيّة» هي ما يمنع التجمّد، والرجوع يحتاج سلسلةً قصيرة لا القائمة كلها
    HISTORY_MAX = 4
    # ══ شاشاتٌ تبقى جاهزة (4.97) ══
    # كانت كل شاشةٍ تُهدم عند الرجوع للرئيسية وتُبنى من جديد عند كل فتح —
    # وهو أكثر ما يؤخّر الدخول للشاشات. الآن تبقى آخر الشاشات المفتوحة
    # مبنيّةً خلف الرئيسية (الأقدم استعمالاً يُهدم إن زادت)، فيُعاد فتحها
    # فوراً ثم تُحدَّث بياناتها. والأكثر استعمالاً تُجهَّز مسبقاً في أوقات
    # الفراغ بعد الدخول (`_start_prebuild`).
    KEEP_ALIVE = 14
    PREBUILD = 8
    # ══ تجهيزٌ لا يُحَسّ (5.0.5) ══
    # التجهيز يجري في خيط الواجهة: شاشةٌ ثقيلة (لوحة التحكم، العملاء…)
    # تُبنى في لحظة فراغ فإذا عادت يدُ المستخدم وجدت النظام «لا يستجيب»
    # ثوانيَ — في كل مرةٍ عند شاشةٍ غير الأخرى. الآن: فراغٌ أطول قبله،
    # ويُبنى هيكل الشاشة وحده (بياناتها تُقرأ عند فتحها كما كانت تُقرأ
    # أصلاً بعد دقيقتين)، والشاشة التي استغرق بناؤها أكثر من
    # `PREBUILD_SLOW` لا تُجهَّز مسبقاً — تُبنى حين تُطلب.
    PREBUILD_IDLE = 4.0
    PREBUILD_SLOW = 0.8

    # ══════════ رأس الصفحة والقائمة (5.1) ══════════
    def _set_page_head(self, node):
        """مسار الشاشة (الرئيسية ‹ قسمها) وأيقونتها فوق عنوانها."""
        path = getattr(self, "page_path", None)
        icon = getattr(self, "page_icon", None)
        if path is None or icon is None:
            return
        # 5.12.146: «فنية» — الاسم والمسار والمجسّم في لوحةٍ واحدة
        art = self._title_look()
        if node is None:
            path.setVisible(False)
            icon.setVisible(False)
            if art:
                from ui.widgets.title_plaque import HOME
                self.title_plaque.show_screen(
                    HOME if self._current_row == 0 else "",
                    self.crumb.text().strip() or "الرئيسية")
            return
        parent = node.parent()
        trail = ["الرئيسية"]
        if parent is not None and parent.text(0):
            trail.append(parent.text(0))
        path.setText("  ‹  ".join(trail))
        if art:
            path.setVisible(False)
            icon.setVisible(False)
            self.title_plaque.show_screen(
                node.data(0, NAV_KEY_ROLE), self.crumb.text(), path.text())
            return
        path.setVisible(True)
        try:
            from ui.widgets.nav_icons import icon_for
            ic = icon_for(node.data(0, NAV_KEY_ROLE))
            px = 22
            pm = ic.pixmap(px, px) if not ic.isNull() else None
        except Exception:
            pm = None
        if pm is not None and not pm.isNull():
            icon.setPixmap(pm)
            icon.setVisible(True)
        else:
            icon.setVisible(False)

    def _title_look(self):
        """لوحةٌ فنية أو الاسم العادي — والهامش يُبقي ارتفاع الشريط نفسه."""
        from ui.widgets import art_strip
        plaque = getattr(self, "title_plaque", None)
        if plaque is None:
            return False
        on = art_strip.art_on()
        self.crumb.setVisible(not on)
        plaque.setVisible(on)
        pad = 5 if on else 7
        if self._sub_row.contentsMargins().top() != pad:
            self._sub_row.setContentsMargins(16, pad, 16, pad)
        from ui.widgets.title_plaque import heads
        kit.root_more(heads(theme.palette(theme.current_theme()))
                      if on else "")
        return on

    def _apply_nav_icons(self):
        """أيقونةٌ لكل بندٍ في القائمة بلون الهوية — وتُعاد مع تبديل المظهر."""
        # 5.4: وضعُ الأيقونة «تغييرٌ» في البند يحفظ ملف الترتيب — فكان يُكتب
        # على القرص مرةً لكل بند (أكثر من خمسين) مع كل دخول. الأيقونة ليست
        # ترتيباً: يُعلَّق الحفظ أثناءها
        was = getattr(self, "_nav_loading", False)
        self._nav_loading = True
        try:
            from ui.widgets import nav_icons
            nav_icons.clear()
            art = nav_icons.art()       # «فنية»: مجسّم كل شاشة (5.12.149)
            self.sidebar.setIconSize(nav_icons.size())
            for it, _parent in self._iter_nav():
                key = it.data(0, NAV_KEY_ROLE)
                sub = it.data(0, NAV_SUB_ROLE)
                it.setIcon(0, nav_icons.art_icon(
                    key, sub[0] if sub else "") if art
                    else nav_icons.icon_for(key))
        except Exception:
            pass
        finally:
            self._nav_loading = was

    def _toggle_nav(self, on):
        """«☰»: القائمة الجانبية داخل الشاشة — وتُطوى مع فتح أي شاشة."""
        panel = getattr(self, "side_panel", None)
        if panel is None or getattr(self, "_current_row", 0) == 0:
            return
        panel.setVisible(bool(on))
        if on:
            try:
                self.sidebar.setFocus()
            except Exception:
                pass

    def _close_screen(self):
        """«رجوع»: إلى الشاشة السابقة كما تُركت، وإلا إلى الرئيسية."""
        hist = getattr(self, "_history", [])
        while hist:
            row = hist.pop()
            if 0 < row < len(self.screens) and row != self._current_row:
                self.switch(row, _back=True)
                return
        self.switch(0)

    def _back_shortcut(self):
        if getattr(self, "_current_row", 0) > 0:
            self._close_screen()

    def _release(self, row):
        """يُغلق شاشةً غادرها المستخدم نهائياً (لا شاشةً في سلسلة الرجوع)."""
        if row <= 0 or row in getattr(self, "_history", []):
            return
        try:
            rel = getattr(self.screens[row], "release", None)
            if callable(rel):
                rel()
        except Exception:
            pass

    def _alive_touch(self, row):
        """آخر استعمالٍ للشاشة — وتُهدم الأقدم إن زادت عن `KEEP_ALIVE`."""
        alive = self.__dict__.setdefault("_alive", [])
        if row in alive:
            alive.remove(row)
        alive.append(row)
        cur = getattr(self, "_current_row", 0)
        while len(alive) > self.KEEP_ALIVE:
            old = next((r for r in alive if r != cur), None)
            if old is None:
                break
            alive.remove(old)
            self._release(old)

    def _screen_key(self, row):
        try:
            node = self._items.get(self.screens[row])
            return node.text(0) if node is not None else ""
        except Exception:
            return ""

    def _count_use(self, row):
        """عدد مرات فتح كل شاشة — به تُعرف الأكثر استعمالاً فتُجهَّز
        مسبقاً. يُحفظ بعد لحظاتٍ لا مع النقرة (لا كتابة تؤخّر الفتح)."""
        key = self._screen_key(row)
        if not key:
            return
        use = self.__dict__.get("_use")
        if use is None:
            use = self._load_use()
        use[key] = int(use.get(key, 0)) + 1
        self._use = use
        t = self.__dict__.get("_use_timer")
        if t is None:
            t = QtCore.QTimer(self)
            t.setSingleShot(True)
            t.setInterval(4000)
            t.timeout.connect(self._save_use)
            self._use_timer = t
        t.start()

    def _load_use(self):
        try:
            from ui.widgets.common import load_pref
            d = json.loads(load_pref("ui.screen_use", "{}") or "{}")
            self._use = d if isinstance(d, dict) else {}
        except Exception:
            self._use = {}
        return self._use

    def _save_use(self):
        try:
            from ui.widgets.common import save_pref
            save_pref("ui.screen_use",
                      json.dumps(self.__dict__.get("_use") or {},
                                 ensure_ascii=False))
        except Exception:
            pass

    # الافتراضي قبل أن يُعرف استعمال المستخدم: دورة اليوم نفسها
    _PREBUILD_DEFAULT = ("مبيعات/مرتجعات", "كشف حساب", "سندات قبض/صرف",
                         "الوارد من التصنيع", "دليل الموديلات", "حركة الطقم",
                         "العملاء — المبيعات والسداد", "لوحة التحكم")

    def _prebuild_order(self):
        use = self.__dict__.get("_use")
        if use is None:
            use = self._load_use()
        rows = {}
        for i in range(1, len(self.screens)):
            k = self._screen_key(i)
            scr = self.screens[i]
            if (k and isinstance(scr, Lazy) and not scr.built
                    and "الحسابات والإيقاف" not in k
                    and self._plan_allows(i)):
                rows[k] = i
        ranked = sorted(rows, key=lambda k: -int(use.get(k, 0)))
        ranked = [k for k in ranked if int(use.get(k, 0)) > 0]
        for k in self._PREBUILD_DEFAULT:
            if k in rows and k not in ranked:
                ranked.append(k)
        return [rows[k] for k in ranked[:self.PREBUILD]]

    def _start_prebuild(self, delay=2500):
        """تجهيز الشاشات الأكثر استعمالاً في أوقات الفراغ (4.97).

        شاشةٌ واحدة في كل نبضة، ولا تُبنى إلا بعد `PREBUILD_IDLE` ثوانٍ
        بلا نقرٍ ولا كتابة — فلا يُزاحم التجهيزُ يدَ المستخدم. فإذا فتح
        الشاشة وجدها جاهزةً فتظهر فوراً وتُحدَّث بياناتها خلفها."""
        if getattr(self, "_pre_timer", None) is not None:
            return
        self._pre_q = self._prebuild_order()
        self._last_input = 0.0
        app = QtWidgets.QApplication.instance()
        if app is not None:
            from ui.widgets import show_hooks
            E = QtCore.QEvent
            show_hooks.listen(app, (E.MouseButtonPress, E.KeyPress, E.Wheel),
                              self._seen_input)
        t = QtCore.QTimer(self)
        t.setInterval(500)
        t.timeout.connect(self._prebuild_step)
        self._pre_timer = t
        QtCore.QTimer.singleShot(int(delay), t.start)

    def _seen_input(self, *_):
        import time as _t
        self._last_input = _t.monotonic()

    def eventFilter(self, obj, ev):
        # خانة البحث وحدها (5.12.141: كان هذا على كل أحداث البرنامج)
        if ev.type() == QtCore.QEvent.FocusIn:
            self._quick_focus(obj)
        return super().eventFilter(obj, ev)

    def _quick_focus(self, obj):
        """فهرس البحث السريع يتجدّد عند التركيز عليه إن تغيّرت الحسابات أو
        الجهات — فيظهر الحساب الجديد **فور إضافته** (5.12.116: كان لا
        يُقرأ إلا بعد ربع دقيقة من آخر قراءة)."""
        try:
            q = self.__dict__.get("quick")
            if q is None or obj is not q.lineEdit() \
                    or q.lineEdit().text().strip():
                return
            if self._quick_stale():
                self._load_quick_index()
        except Exception:
            pass

    @staticmethod
    def _quick_sign():
        """بصمة الحسابات والجهات: تتغيّر بإضافةٍ أو حذفٍ أو تعديل اسمٍ أو
        تجميد — استعلامٌ خفيف (أقل من جزءٍ من الثانية)."""
        with db(readonly=True) as conn:
            a = conn.execute(
                "SELECT code, name, is_postable, is_active FROM accounts"
                " ORDER BY id").fetchall()
            e = conn.execute("SELECT account_id, name FROM entities WHERE"
                             " is_deleted=0 ORDER BY id").fetchall()
        return hash((tuple(map(tuple, a)), tuple(map(tuple, e))))

    def _quick_stale(self):
        return self._quick_sign() != self.__dict__.get("_quick_sig")

    def _quick_typed(self, text):
        """يكتب والخانة مفتوحةٌ من قبل: أول حرفٍ يقرأ الجديد كذلك — وما
        كُتب يبقى كما هو."""
        try:
            if len(str(text).strip()) != 1 or not self._quick_stale():
                return
            self._load_quick_index()
            self.quick.lineEdit().setText(text)
            self.quick._typed(text)
        except Exception:
            pass

    def _prebuild_step(self):
        import time as _t
        q = getattr(self, "_pre_q", [])
        if not q:
            try:
                self._pre_timer.stop()
                QtWidgets.QApplication.instance().removeEventFilter(self)
            except Exception:
                pass
            self._save_prebuild_costs()
            return
        if _t.monotonic() - getattr(self, "_last_input", 0.0) \
                < self.PREBUILD_IDLE:
            return                  # المستخدم يعمل — يُنتظر فراغه
        row = q.pop(0)
        scr = self.screens[row]
        if not isinstance(scr, Lazy) or scr.built \
                or row == getattr(self, "_current_row", 0):
            return
        key = self._screen_key(row)
        costs = self._prebuild_costs()
        cost = float(costs.get(key, 0) or 0)
        if cost > self.PREBUILD_SLOW:
            # ثقيلة: تُبنى عند طلبها. وتُعاد تجربتها بعد جلساتٍ (الجهاز
            # ربما كان مشغولاً يوم قيست)
            costs[key] = round(cost * 0.85, 2)
            self._costs_dirty = True
            return
        t0 = _t.monotonic()
        try:
            scr.ensure()
            alive = self.__dict__.setdefault("_alive", [])
            if row not in alive:
                alive.insert(0, row)      # الأقدم: يُهدم أولاً إن زادت
        except Exception:
            pass
        dt = _t.monotonic() - t0
        if key:
            costs[key] = round(dt, 2)
            self._costs_dirty = True
        try:
            from services import health
            if dt > 1.0:
                health.log_slow("prebuild", dt, key)
        except Exception:
            pass

    def _prebuild_costs(self):
        c = self.__dict__.get("_pre_costs")
        if c is None:
            try:
                from ui.widgets.common import load_pref
                c = json.loads(load_pref("ui.prebuild_cost", "{}") or "{}")
                c = c if isinstance(c, dict) else {}
            except Exception:
                c = {}
            self._pre_costs = c
        return c

    def _save_prebuild_costs(self):
        if not getattr(self, "_costs_dirty", False):
            return
        self._costs_dirty = False
        try:
            from ui.widgets.common import save_pref
            save_pref("ui.prebuild_cost",
                      json.dumps(self._prebuild_costs(), ensure_ascii=False))
        except Exception:
            pass

    def _release_old(self, row):
        if row != getattr(self, "_current_row", 0):
            self._release(row)

    def _update_back_btn(self):
        hist = getattr(self, "_history", [])
        prev = hist[-1] if hist else 0
        name = ""
        if prev > 0:
            node = self._items.get(self.screens[prev])
            name = node.text(0) if node is not None else ""
        if name:
            short = name if len(name) <= 22 else name[:21] + "…"
            self._set_back_text(f"→  رجوع: {short}")
            self.btn_close.setToolTip(f"العودة إلى «{name}» كما تركتها"
                                      "  (Alt+←)")
        else:
            self._set_back_text("→  رجوع")
            self.btn_close.setToolTip("العودة إلى الواجهة الرئيسية  (Alt+←)")

    def _set_back_text(self, text):
        """نصّ «رجوع» كاملاً — ويختصره شريط الشاشة إن ضاق (`bar_fit`)."""
        self.btn_close.setProperty("fullText", text)
        self.btn_close.setText(text)

    def _guard_screen(self, row):
        """يحرس الشاشات الحسّاسة برمز دخول قبل فتحها.

        5.12.143: وخطأٌ في السؤال نفسه لا يفتحها — كان يُبلع فتُفتح بلا رمز."""
        cls = label = ""
        try:
            scr = self.screens[row] if 0 <= row < len(self.screens) else None
            # بلا بناء الشاشة (4.79): `real` و`title` على غلافٍ لم يُبنَ
            # يبنيانها هنا قبل أي رسم — فكانت كل نقرةٍ تنتظر البناء كاملاً
            if isinstance(scr, Lazy):
                real = scr.__dict__.get("_real")
                label = scr.__dict__.get("_title") or ""
            else:
                real = scr
                label = getattr(scr, "title", "") or ""
            cls = type(real).__name__ if real is not None else ""
        except Exception:                            # noqa: BLE001
            pass
        if "الحسابات والإيقاف" not in label and cls != "SuperAdminScreen":
            return True
        try:
            from ui.super_admin_screen import SuperAdminScreen as _S
            return bool(_S.request_access(self))
        except Exception as e:                       # noqa: BLE001
            err(self, e)
            return False

    def switch(self, row, _back=False):
        """ينتقل لشاشة — ويُغلق السابقة تماماً.

        **شاشة واحدة حيّة في كل لحظة**: إبقاء كل الشاشات في الذاكرة
        يجعل أحداث تغيير الحجم والمؤقّتات تتفاعل بينها فيتجمّد
        النظام عند العودة لشاشة سابقة. الإغلاق عند الخروج يمنع ذلك
        نهائياً، والشاشة تُبنى من جديد ببيانات محدّثة عند فتحها.
        """
        if row < 0 or row >= len(self.screens):
            return
        # شاشةٌ خارج اشتراك الحساب لا تُفتح — ولو من رابطٍ داخل شاشة
        if not self._plan_allows(row):
            info(self, "هذه الشاشة غير مفعّلة في اشتراك هذا الحساب.\n"
                       "يرجى مراجعة الإدارة لإضافتها.")
            return
        # الشاشات الحسّاسة تُحرس برمز دخول قبل فتحها
        if not self._guard_screen(row):
            return
        # ══ أول فتحٍ لشاشة (4.80): تُبنى وتُحمَّل بياناتها **قبل** أن
        # تظهر، فتظهر كاملةً مرةً واحدة — لا «جارٍ فتح…» ثم الشاشة.
        # والقائمة تُرسم أولاً فيُرى تحديدُ البند مع النقرة نفسها.
        target = self.screens[row]
        fresh = isinstance(target, Lazy) and not target.built
        if fresh:
            try:
                sb = getattr(self, "sidebar", None)
                if sb is not None and sb.isVisible():
                    sb.repaint()
            except Exception:
                pass
            import time as _tm
            _t0 = _tm.perf_counter()
            try:
                target.ensure()
                fn = getattr(target.real, "refresh", None)
                if callable(fn):
                    fn()
            except Exception:
                pass
            # 5.3.6: فتحٌ بطيء يُسجَّل باسم الشاشة — دليلٌ لا تخمين
            _dt = _tm.perf_counter() - _t0
            if _dt > 1.5:
                try:
                    from services import health
                    node = self._items.get(target)
                    health.log_slow(
                        f"فتح شاشة «{node.text(0) if node else row}»", _dt)
                except Exception:
                    pass
        # نتتبّع الشاشة الحالية بأنفسنا: `stack.currentIndex()` قد
        # لا يعكس الحالة فوراً في كل الأحوال.
        prev = getattr(self, "_current_row", 0)
        self._current_row = row
        self.stack.setCurrentIndex(row)
        # قبل هدم أي شاشةٍ قديمة: شريط أقسام المغادَرة يعود إليها
        self._mount_page_tabs(target)
        # لون العملية (5.2.2): لكل شاشةٍ لونها، ولا يبقى لونُ شاشةٍ غادرناها
        self._apply_page_tone(target)
        # ══ سلسلة الرجوع ══
        # الانتقال من شاشةٍ إلى أخرى يُبقي الأولى حيّةً خلفها (فيعود
        # إليها «رجوع» كما تُركت). والرجوع يُغلق الشاشة المغادَرة،
        # والرئيسية تُغلق السلسلة كلها. وما زاد عن الحدّ يُغلق أقدمه.
        hist = self.__dict__.setdefault("_history", [])
        if row == 0:
            hist.clear()
        else:
            if row in hist:
                hist.remove(row)
            if prev != row and prev > 0 and not _back:
                if prev in hist:
                    hist.remove(prev)
                hist.append(prev)
                while len(hist) > self.HISTORY_MAX:
                    hist.pop(0)
            # تبقى مبنيّةً (4.97) — والأقدم استعمالاً يُهدم إن زادت
            self._alive_touch(row)
            self._count_use(row)
        screen = self.screens[row]
        node = self._items.get(screen)
        self.crumb.setText(
            node.text(0) if node is not None else config.COMPANY_NAME)
        self._set_page_head(node)
        # إخفاء الشريط الجانبي تماماً عند فتح أي شاشة فرعية لتتوسّع
        # لكامل عرض النافذة، وإظهاره عند العودة لشاشة الترحيب.
        is_sub = row != 0
        # ══ لا تُظهر شيئاً بلا أب ══
        # `switch(0)` تُستدعى أثناء التهيئة — قبل أن يُبنى العمود
        # الجانبي. وكان البديل حينها شجرةَ التنقّل نفسها وهي بلا أبٍ
        # بعد، و«إظهارُ» widget بلا أب يجعله **نافذةً مستقلة**:
        # فتومض شجرةٌ عاريةٌ على الشاشة لحظةً بعد تسجيل الدخول ثم
        # تختفي حين تُضمّ إلى مكانها. وهي «النوافذ السريعة» التي
        # شُكي منها. الآن: إن لم يُبنَ العمود تُحفظ الحالة وتُطبَّق
        # عند بنائه — ولا يُعرض شيءٌ بلا أب أبداً.
        panel = getattr(self, "side_panel", None)
        if panel is not None:
            panel.setVisible(not is_sub)
        else:
            self._panel_visible = not is_sub
        self.btn_close.setVisible(is_sub)      # زر الرجوع في كل شاشة فرعية
        nav = getattr(self, "btn_nav", None)
        if nav is not None:
            nav.blockSignals(True)
            nav.setChecked(False)              # كل شاشةٍ تُفتح بعرضها كاملاً
            nav.blockSignals(False)
            nav.setVisible(is_sub)
        if is_sub and hasattr(self, "_items"):
            self._update_back_btn()
        # ══ الشريط الأسود العلوي في الرئيسية وحدها (4.31) ══
        # العنوان والبحث والعيار و«تحديث» و«عرض» أدوات الواجهة، لا
        # الشاشة: داخلها يُطوى الشريط فترتفع الشاشة وتأخذ جداولها
        # الارتفاع كله. ويعود فور الرجوع إلى الرئيسية.
        # (بلا أب بعدُ أثناء التهيئة: إظهارُه حينها يجعله نافذةً تومض)
        hb = getattr(self, "_header_bar", None)
        if hb is not None and hb.parentWidget() is not None:
            hb.setVisible(not is_sub)
        # سعر الذهب في الواجهة الرئيسية وحدها — داخل الشاشة لا يزاحمها
        gb = getattr(self, "gold_bar", None)
        if gb is not None:
            if not is_sub:
                # أدوات الشاشة المغلقة تُفرَّغ **قبل** ظهور شريط السعر:
                # لو اجتمعا لحظةً لطلب الشريط الفرعي عرضهما معاً فتتّسع
                # النافذة خارج الشاشة وينزاح الشريط الجانبي عن مكانه
                self._mount_screen_tools(None)
            gb.setVisible(not is_sub)
        # ══ شريط الحالة في الرئيسية وحدها ══
        # داخل الشاشة كل سطرٍ للجدول: الشريط السفلي يُطوى ويعود
        # عند الرجوع إلى الرئيسية.
        if getattr(self, "_sb_user", None) is not None:
            self.statusBar().setVisible(not is_sub)
        self.btn_notes.setVisible(False)
        if is_sub:
            QtCore.QTimer.singleShot(250, self._update_notes_btn)
        # التحديث مؤجَّل لدورة أحداث لاحقة: يظهر التبديل فورياً
        # ثم تُحمَّل البيانات — فلا تتجمّد الواجهة أثناء الاستعلام.
        # والشاشة المبنيّة الآن حُمّلت قبل ظهورها: لا تُقرأ مرتين.
        # (أدوات الشاشة ومقاس شريطها معها قبل أول رسمة — 5.12.146)
        self._tools_in(screen)
        if hasattr(screen, "refresh") and not fresh:
            self._schedule_refresh()
        elif fresh:
            self._mark_read(target)

    # ══ 5.12.33: فحص التحديثات كل ساعة — و«⬆ تحديث جديد» في الشريط السفلي ══
    def _start_update_watch(self):
        from ui.widgets import update_banner as _ub
        self._upd_last = 0.0        # آخر فحصٍ أُطلق
        t = QtCore.QTimer(self)
        t.timeout.connect(self._update_tick)
        t.start(15 * 1000)          # قراءة النتيجة (لا اتصال) كل 15 ثانية
        self._upd_timer = t
        QtCore.QTimer.singleShot(_ub.FIRST_CHECK_S * 1000,
                                 self._update_check_now)

    def _update_check_now(self):
        """فحصٌ في خيطٍ جانبي — بلا إنترنت أو بلا سحابة مضبوطة: لا شيء."""
        import time as _t
        self._upd_last = _t.time()
        try:
            from services import update_channel
            if update_channel.manifest_url():
                update_channel.start_background_check(delay=0.0)
        except Exception:
            pass

    def _update_tick(self):
        import time as _t
        from ui.widgets import update_banner as _ub
        if _t.time() - getattr(self, "_upd_last", 0) >= _ub.CHECK_EVERY_MIN * 60:
            self._update_check_now()
        try:
            from services import update_channel
            st = update_channel.status()
        except Exception:
            return
        info = st.get("info") or {}
        if not (st.get("available") and info.get("newer")):
            self.update_banner.clear()
            return
        v = str(info.get("version") or "")
        if getattr(self, "_upd_lit", "") != v:   # الزر يتلوّن مرةً لكل إصدار
            self._upd_lit = v
            self._on_update_checked()
        self.update_banner.show_for(v, info.get("date", ""))

    def do_publish_update(self):
        """«📤 نشر التحديث لكل المصانع» (5.12.34) — من جهاز المدير وبمفتاحه."""
        if not self.is_super:                    # 5.12.103: المدير العام وحده
            return
        from pathlib import Path
        from services import update_publish as up, updater
        url, key = up.creds()
        # 5.12.36: جهازٌ يدخل بالحساب المحلي بلا إعدادات سحابة: يُلصق رابط
        # المشروع مع المفتاح مرةً واحدة
        if not (url and key) and not self._link_publish_key(url):
            return
        if not self._ensure_update_bucket():
            return
        start = str(Path.home() / "Downloads")
        path, _f = QtWidgets.QFileDialog.getOpenFileName(
            self, "اختر ملف التحديث الذي ثبّته وجرّبته", start,
            "حزمة تحديث (*.jup)")
        if not path:
            return
        ok, pkg, ex = run_bg(lambda: updater.inspect(path), parent=self,
                             text="فحص ملف التحديث…", stage="نشر التحديث")
        if ex or not ok or not pkg:
            err(self, f"ملف التحديث غير صالح: {ex or 'تعذّر فحصه'}")
            return
        if not pkg.get("is_same"):
            warn(self, f"هذا الملف إصداره {pkg['version']}، والمثبَّت على هذا "
                       f"الجهاز {pkg['current']}.\n\nثبّته على هذا الجهاز وجرّبه "
                       "أولاً، ثم انشره — فلا يصل المشتركين إلا ما جرّبته.")
            return
        ok, pub, ex = run_bg(up.published, parent=self,
                             text="قراءة الإصدار المنشور…", stage="نشر التحديث",
                             timeout=40.0)
        if ex or not ok:
            err(self, f"تعذّر الاتصال بالسحابة: {ex or 'انتهت المهلة'}")
            return
        if pub and up._vt(pub.get("version")) >= up._vt(pkg["version"]):
            info(self, f"الإصدار {pub.get('version')} منشورٌ أصلاً لكل المشتركين "
                       "— لا شيء جديد للنشر.", "لا جديد")
            return
        if not ask(self,
                   f"سيُنشر الإصدار {pkg['version']} لكل المشتركين.\n"
                   f"المنشور الآن: {(pub or {}).get('version') or 'لا شيء'}\n\n"
                   "خلال ساعة يرى كل برنامج «يتوفّر تحديث جديد — ⬆ تحديث الآن».\n"
                   "متأكد؟", "نشر التحديث لكل المشتركين"):
            return
        ok, res, ex = run_bg(
            lambda: up.publish_package(path, require_running=True),
            parent=self,
            text="جارٍ نشر التحديث لكل المشتركين… (دقيقة تقريباً)",
            stage="نشر التحديث", timeout=900.0)
        if ex or not ok or not res:
            err(self, f"لم يكتمل النشر: {ex or 'انتهت المهلة'}\n\nالمشتركون لم "
                      "تُبلَّغ بشيءٍ ناقص — أعد المحاولة بعد التأكد من الإنترنت.")
            return
        extra = f"\n⚠ {res['warn']}" if res.get("warn") else ""
        if res.get("factory_copy"):
            extra += ("\n\nللمشتركين غير المربوطين بالسحابة: أرسل لهم مرةً واحدة "
                      f"الملف «{Path(res['factory_copy']).name}» (بجوار ملفك) — "
                      "بعد تثبيته يصلها كل تحديثٍ قادم تلقائياً.")
        info(self, f"تم نشر الإصدار {res['version']} لكل المشتركين ✓\n\n"
                   f"تحقّقتُ من الملف المنشور ({res['size'] / 1048576:.1f} م.ب) "
                   "كما يحمّله كل جهاز.\n"
                   f"مساحة التحديثات في السحابة ≈ {res['left'] / 1048576:.0f}"
                   " م.ب (آخر تحديثين فقط)." + extra, "تم النشر")

    def _desktop_dir(self):
        """سطح المكتب الظاهر (ولو كان في OneDrive) — أو None."""
        d = QtCore.QStandardPaths.writableLocation(
            QtCore.QStandardPaths.DesktopLocation)
        return d if d and QtCore.QFileInfo(d).isDir() else None

    def do_customer_file(self):
        """«💬 إرسال البرنامج لعميل جديد» (5.12.105): ملفٌّ مضغوط نحو 2 ميجا
        يُلصق في واتساب — يفتحه العميل فينزّل البرنامج ويثبّته."""
        if not self.is_super:
            return None
        from services import customer_setup as cs
        try:
            creds = cs.public_creds()
            cs.payload(*creds)
        except Exception as e:                   # noqa: BLE001
            err(self, f"لا يمكن تجهيز الملف من هذا الجهاز:\n{e}\n\n"
                      "جهّزه من جهازٍ يدخل فيه العملاء بحساباتهم.")
            return None
        desk = self._desktop_dir()
        ok, res, ex = run_bg(lambda: cs.make_file(desk, creds=creds),
                             parent=self, text="جارٍ تجهيز الملف…",
                             stage="ملف البرنامج لعميل", timeout=600.0)
        if ex or not ok or not res:
            err(self, f"لم يكتمل تجهيز الملف: {ex or 'انتهت المهلة'}")
            return None
        from ui.customer_link_dialog import CustomerFileDialog
        dlg = CustomerFileDialog(self, res["path"], res["message"],
                                 res["size"])
        dlg.exec_()
        if dlg.wants_link:
            return self.do_customer_link()
        return res

    def do_customer_link(self):
        """«🔗 رابط البرنامج لعميل جديد» (5.12.103): رابطٌ قصير يُرسل رسالةً
        بواتساب — يفتحه العميل فينزل ملفٌ صغير ينزّل البرنامج ويثبّته."""
        if not self.is_super:
            return None
        from services import customer_setup as cs
        from services import update_publish as up
        try:
            url, key, upd = cs.public_creds()
            cs.payload(url, key, upd)
        except cs.SetupError as e:
            err(self, f"لا يمكن تجهيز الرابط من هذا الجهاز:\n{e}")
            return None
        except Exception as e:                   # noqa: BLE001
            err(self, f"تعذّر قراءة إعدادات الاتصال: {e}")
            return None
        purl, skey = up.creds()
        if not (purl and skey) and not self._link_publish_key(purl):
            return None
        if not self._ensure_update_bucket():
            return None
        ok, res, ex = run_bg(lambda: cs.make_link(creds=(url, key, upd)),
                             parent=self, text="جارٍ تجهيز الرابط…",
                             stage="رابط البرنامج لعميل", timeout=600.0)
        if ex or not ok or not res:
            err(self, f"لم يكتمل تجهيز الرابط: {ex or 'انتهت المهلة'}")
            return None
        from ui.customer_link_dialog import CustomerLinkDialog
        CustomerLinkDialog(self, res["link"], res["message"]).exec_()
        return res

    def do_customer_setup(self):
        """«📦 ملف تثبيت لعميل جديد» (5.12.37): ملفٌّ واحد يثبّت البرنامج
        ويحمل رابط السحابة والمفتاح العام — فيدخل العميل بحسابه مباشرة."""
        if not self.is_super:
            return None
        from services import customer_setup as cs
        try:
            url, key, upd = cs.public_creds()
            cs.payload(url, key, upd)
        except cs.SetupError as e:
            err(self, f"لا يمكن تجهيز ملف التثبيت من هذا الجهاز:\n{e}\n\n"
                      "جهّزه من جهازٍ يدخل فيه العملاء بحساباتهم.")
            return None
        except Exception as e:                   # noqa: BLE001
            err(self, f"تعذّر قراءة إعدادات الاتصال: {e}")
            return None
        if not ask(self, "سيُحمَّل آخر ملف تثبيت منشور (نحو 150 م.ب) ويُضاف "
                         "إليه رابط السحابة والمفتاح العام فقط (لا مفاتيح "
                         "سرية)، ويُحفظ على سطح المكتب.\n\nانقله للعميل "
                         "الجديد بفلاشة: يضغطه مرتين فيُثبَّت البرنامج ويفتح، ثم يدخل "
                         "بالحساب الذي أنشأته له.\n\nمتابعة؟",
                   "ملف تثبيت لعميل جديد"):
            return None
        desk = self._desktop_dir()
        ok, res, ex = run_bg(lambda: cs.make_for_customer(
            desk, creds=(url, key, upd)), parent=self,
            text="جارٍ تحميل ملف التثبيت وتجهيزه… (دقائق حسب سرعة الإنترنت)",
            stage="ملف تثبيت لعميل", timeout=3600.0)
        if ex or not ok or not res:
            err(self, f"لم يكتمل تجهيز الملف: {ex or 'انتهت المهلة'}")
            return None
        info(self, f"تم ✓ — ملف التثبيت جاهز على سطح المكتب:\n\n"
                   f"{res['path']}\n\nالإصدار {res['version']}. انقله للعميل "
                   "بفلاشة كما هو (وللإرسال بواتساب استعمل «💬 إرسال "
                   "البرنامج» بدله). إن ظهرت رسالة «Windows protected "
                   "your PC» يضغط «More info» ثم «Run anyway».",
             "ملف تثبيت لعميل جديد")
        try:
            from pathlib import Path
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(
                str(Path(res["path"]).parent)))
        except Exception:
            pass
        return res

    def _link_publish_key(self, url):
        """مفتاح الخدمة (ورابط المشروع إن لم يُعرف) غير محفوظ: يلصقهما المدير
        مرةً في برنامجه ويُحفظان على هذا الجهاز وحده."""
        from services import update_publish as up
        from ui import publish_key_dialog as pkd
        known = url
        while True:
            got = pkd.ask_service_key(self, need_url=not known)
            if not got or not got.get("key"):
                return False
            key = got["key"]
            url = known or up.normalize_url(got.get("url"))
            if not url.startswith(("https://", "http://127.0.0.1")):
                warn(self, "رابط المشروع غير صحيح — انسخ «Project URL» كاملاً "
                           "(يبدأ بـ https://)")
                continue
            ok, st, ex = run_bg(lambda: up.check_key(url, key), parent=self,
                                text="التحقق من المفتاح…", stage="نشر التحديث",
                                timeout=40.0)
            if ex or not ok:
                err(self, f"تعذّر الاتصال بالسحابة للتحقق: {ex or 'انتهت المهلة'}")
                return False
            if st == "bad_key":
                warn(self, "المفتاح غير صحيح أو بلا صلاحية — انسخ مفتاح "
                           "«service_role» (أو «secret») كاملاً وحاول ثانيةً")
                continue
            if st not in ("ok", "no_bucket"):
                err(self, f"ردٌّ غير متوقع من السحابة ({st}) — حاول لاحقاً")
                return False
            try:
                up.save_key(key, url)
            except Exception as e:
                err(self, f"تعذّر حفظ المفتاح على هذا الجهاز: {e}")
                return False
            info(self, "تم ربط النشر بحسابك ✓ — المفتاح محفوظٌ على هذا الجهاز "
                       "وحده، ولن يُطلب ثانيةً.", "تم الربط")
            return True

    def _ensure_update_bucket(self):
        """مساحة «app-updates» غير موجودة: تُنشأ عامّة القراءة بموافقته."""
        from services import update_publish as up
        url, key = up.creds()
        ok, st, ex = run_bg(lambda: up.check_key(url, key), parent=self,
                            text="التحقق من مساحة التحديثات…",
                            stage="نشر التحديث", timeout=40.0)
        if ex or not ok:
            err(self, f"تعذّر الاتصال بالسحابة: {ex or 'انتهت المهلة'}")
            return False
        if st == "ok":
            return True
        if st == "bad_key":
            warn(self, "مفتاح الخدمة المحفوظ على هذا الجهاز لم يعد صالحاً — "
                       "الصق المفتاح الجديد")
            return self._link_publish_key(url) and self._ensure_update_bucket()
        if st != "no_bucket":
            err(self, f"ردٌّ غير متوقع من السحابة ({st}) — حاول لاحقاً")
            return False
        if not ask(self, f"مساحة التحديثات «{up.BUCKET}» غير موجودة في حسابك.\n"
                         "أُنشئها الآن (مرةً واحدة)؟ تقرأ منها الأجهزة التحديثات "
                         "ولا يكتب فيها غيرك.", "مساحة التحديثات"):
            return False
        ok, _r, ex = run_bg(lambda: up.create_bucket(url, key), parent=self,
                            text="إنشاء مساحة التحديثات…", stage="نشر التحديث",
                            timeout=40.0)
        if ex or not ok:
            err(self, f"تعذّر إنشاء مساحة التحديثات: {ex or 'انتهت المهلة'}")
            return False
        return True

    def _update_from_banner(self):
        """«⬆ تحديث الآن» من الشريط: التحميل والتثبيت مباشرةً."""
        try:
            from services import update_channel
            st = update_channel.status()
            info = st.get("info") if st.get("available") else None
            if info and info.get("newer"):
                self.update_banner.clear()
                self._online_update(info)
                return
        except Exception:
            pass
        self.do_update()

    def _on_update_checked(self):
        """يضيء زر التحديثات إن كان هناك إصدار أحدث منشور."""
        try:
            from services import update_channel
            st = update_channel.status()
            if not st.get("available"):
                return
            info = st.get("info") or {}
            v = info.get("version", "")
            # 5.12.99: النصّ نفسه (لا يطول فيزاحم الشريط العلوي) — اللون وحده
            self.btn_update.setObjectName("updateReady")
            self.btn_update.setToolTip(
                f"الإصدار {v} متاح للتحميل — اضغط للتثبيت")
            # إعادة تطبيق النمط ليأخذ الشكل الجديد
            self.btn_update.setStyleSheet(self.btn_update.styleSheet())
            self.btn_update.style().unpolish(self.btn_update)
            self.btn_update.style().polish(self.btn_update)
        except Exception:
            pass

    def _online_update(self, info):
        """يحمّل التحديث من الإنترنت ويثبّته."""
        from services import update_channel
        prog = QtWidgets.QProgressDialog(
            "جارٍ تحميل التحديث…", "إلغاء", 0, 100, self)
        prog.setWindowTitle("تحديث عبر الإنترنت")
        prog.setMinimumWidth(400)
        prog.setAutoClose(False)
        prog.setWindowModality(QtCore.Qt.WindowModal)
        prog.show()
        QtWidgets.QApplication.processEvents()

        def work(box):
            def on_prog(got, total):
                if box["cancel"]:
                    raise ValueError("أُلغي التحميل")
                if total:
                    box["val"] = int(got * 100 / total)
                    box["msg"] = (f"جارٍ التحميل… {got / 1048576:.1f} من "
                                  f"{total / 1048576:.1f} ميجابايت")
                else:
                    box["msg"] = f"جارٍ التحميل… {got / 1048576:.1f} ميجابايت"

            def on_step(msg):
                box["msg"] = str(msg)
            return update_channel.download_and_apply(
                info, on_progress=on_prog, on_step=on_step)

        res = self._run_update_bg(prog, work, allow_cancel=True)
        self._update_done(res)

    def _run_update_bg(self, prog, fn, allow_cancel=False):
        """التحميل والتثبيت في خيطٍ جانبي والواجهة حيّة (5.11.2).

        فحصُ التحديث يشغّل البرنامج نفسه في عمليةٍ ثانية ويستغرق 25–30
        ثانية على أجهزة المصانع، وكان يجري على خيط الواجهة فيُعلن ويندوز
        «لا يستجيب» طوالها. هنا يعمل `fn(box)` في خيطٍ جانبي ويكتب في
        `box` نصّ المرحلة ونسبتها فقط، والواجهة وحدها تعرضهما."""
        import threading
        box = {"msg": None, "val": None, "cancel": False, "done": False,
               "res": None, "err": None}

        def _work():
            try:
                box["res"] = fn(box)
            except Exception as e:          # noqa: BLE001 — يُنقل لا يُبتلع
                box["err"] = e
            finally:
                box["done"] = True

        th = threading.Thread(target=_work, daemon=True, name="apply_update")
        th.start()
        flags = (QtCore.QEventLoop.AllEvents if allow_cancel
                 else QtCore.QEventLoop.ExcludeUserInputEvents)
        try:
            while not box["done"]:
                if box["msg"] is not None and prog.labelText() != box["msg"]:
                    prog.setLabelText(box["msg"])
                if box["val"] is not None and prog.value() != box["val"]:
                    prog.setValue(box["val"])
                if allow_cancel and prog.wasCanceled():
                    box["cancel"] = True
                QtWidgets.QApplication.processEvents(flags, 50)
                th.join(0.03)
        finally:
            prog.close()
        if box["err"] is not None:
            raise box["err"]
        return box["res"]

    def _boot_ok(self):
        try:
            import code_overlay
            code_overlay.boot_ok()
        except Exception:
            pass

    def _warn_late_payers(self):
        """تنبيهٌ صغير مرةً في اليوم: عملاء تجاوزوا مدة السداد (5.11.19)."""
        try:
            import datetime as _dt
            from models import customer_board as _cb, fiscal
            today = _dt.date.today().isoformat()
            key = f"late_pay_seen:{self.user.get('username')}"
            with db(readonly=True) as c:
                if str(fiscal.get_setting(c, key, "") or "") == today:
                    return
                days = _cb.late_days(c)
                late = _cb.late_payers(c, days)
            with db() as c:
                fiscal.set_setting(c, key, today, self.user.get("username"))
            if late:
                self.toast(f"⚠ {len(late)} عميلاً لم يسدّدوا منذ أكثر من {days}"
                           " يوماً — القائمة في «العملاء — المبيعات والسداد»",
                           7000)
        except Exception:
            pass

    def _say_recovered(self):
        """5.12.119: ملف البيانات كان مفقوداً أو تالفاً فاستُعيد وحده من آخر
        نسخةٍ سليمة عند الدخول — يُقال مرةً واحدة، فقد يكون بعدها عملٌ."""
        text = (self.user or {}).pop("recovered", "")
        if text:
            info(self, text + ".")

    def _announce_version(self):
        """أول تشغيلٍ بإصدارٍ جديد: «✔ تم التحديث إلى …» — مرةً واحدة."""
        try:
            import config
            from models import fiscal
            v = str(config.APP_VERSION)
            with db(readonly=True) as c:
                seen = str(fiscal.get_setting(c, "app_last_version", "") or "")
            if seen == v:
                return
            with db() as c:
                fiscal.set_setting(c, "app_last_version", v,
                                   self.user.get("username"))
            if seen:
                self.toast(f"✔ تم التحديث إلى الإصدار {v}", 4500)
        except Exception:
            pass

    def _update_done(self, res):
        """اكتمل التثبيت ⇒ يُعاد تشغيل البرنامج وحده (5.11.7).

        كان يسأل «إعادة التشغيل الآن؟» فمن أجّلها بقي على الإصدار القديم في
        الذاكرة والجديد على القرص — ويبدو التحديث كأنه لم يُثبَّت."""
        # 5.11.9: بلا رسالةٍ تنتظر نقرة — إشعارٌ قصير ثم يُعاد الفتح وحده
        # (ويفتح الجديد مباشرةً لصاحبه بلا شاشة دخول)
        try:
            self.toast(f"✔ اكتمل التحديث إلى الإصدار {res['version']} — "
                       "يُعاد فتح البرنامج الآن…", 3000)
        except Exception:
            pass
        QtCore.QTimer.singleShot(900, lambda: self._restart_app())

    def _restart_app(self, resume=True):
        """يُغلق البرنامج ويفتحه من جديد (exe أو من المصدر).

        5.11.7: الجديد لا يبدأ إلا **بعد خروج القديم تماماً**: كان يبدأ فوراً
        والقديم ما زال يُغلق (نسخةٌ احتياطية · الرابط)، فيحاول تبديل ملفّات
        التحديث وهي قيد الاستعمال فيفشل ويعمل بالقديم. والقديم يُغلق بإغلاقه
        العادي (المسوّدات · نسخة الخروج · خادم الرابط) ثم يُنهى إن تأخّر."""
        import os
        import threading
        try:
            # 5.11.9: يفتح الجديد مباشرةً لصاحبه — بلا شاشة دخولٍ ثانية
            spawn_again(self.user if resume else None)
        except Exception as e:                      # noqa: BLE001
            err(self, f"أعد تشغيل البرنامج يدوياً لتفعيل التحديث.\n{e}")
            return
        # إغلاقٌ حقيقي لا إخفاءٌ بجوار الساعة — وسريع (5.11.9): نسخةٌ
        # احتياطية أُخذت قبل التثبيت نفسه، فلا تُعاد عند الإغلاق
        self._quitting = True
        self._fast_exit = True
        try:
            self.close()
        except Exception:
            pass
        tray = self.__dict__.get("_tray")
        if tray is not None:
            tray.hide()
        # خيطٌ يبقى يعمل (خادم الرابط مثلاً) لا يمنع الخروج
        threading.Timer(6.0, lambda: os._exit(0)).start()
        QtWidgets.QApplication.quit()

    def do_update(self):
        """يرفع حزمة تحديث على النسخة القائمة — بضمانات كاملة."""
        try:
            from services import update_channel, updater
            # ══ أولاً: التحقق عبر الإنترنت ══
            # في خيطٍ جانبي: خادمٌ لا يستجيب كان يترك النافذة سوداء
            # حتى تنتهي مهلة الاتصال.
            def _check():
                st = update_channel.status()
                return (st.get("info") if st.get("available")
                        else update_channel.check())

            online = None
            try:
                ok, online, _ex = run_bg(
                    _check, parent=self, text="جارٍ التحقق من التحديثات…",
                    stage="فحص التحديث", timeout=25.0)
                if not ok or _ex or (online and not online.get("newer")):
                    online = None
            except Exception:
                online = None      # بلا إنترنت: نتابع بالملف المحلي

            if online:
                msg = [
                    f"يتوفّر تحديث جديد: الإصدار {online['version']}",
                    f"الإصدار المثبَّت: {online['current']}",
                ]
                if online.get("date"):
                    msg.append(f"تاريخ النشر: {online['date']}")
                if online.get("size"):
                    msg.append(
                        f"الحجم: {online['size'] / 1048576:.1f} ميجابايت")
                msg.append("")
                msg.append("يُحمَّل من السحابة، وتُطابَق بصمته قبل "
                           "التثبيت، وتُؤخذ نسخة احتياطية أولاً — "
                           "والبيانات لا تُمسّ.")
                if online.get("notes"):
                    msg.append("")
                    msg.append("ما في هذا التحديث:")
                    msg.append(str(online["notes"])[:900])
                msg.append("")
                msg.append("تحميل التحديث وتثبيته الآن؟")
                if ask(self, "\n".join(msg)):
                    self._online_update(online)
                    return

            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, "اختر حزمة التحديث (ملف محفوظ)", "",
                "حزمة تحديث (*.zip *.jup)")
            if not path:
                return
            info = updater.inspect(path)
            msg = [
                f"الإصدار في الحزمة: {info['version']}",
                f"الإصدار المثبَّت:   {info['current']}",
                f"عدد الملفات: {info['files']}",
            ]
            if info.get("date"):
                msg.append(f"تاريخ الحزمة: {info['date']}")
            msg.append("")
            if info["is_older"]:
                msg.append("⚠ الحزمة **أقدم** من المثبَّت — التثبيت "
                           "يُرجع النظام للخلف.")
            elif info["is_same"]:
                msg.append("ℹ الحزمة بنفس الإصدار المثبَّت.")
            msg.append("")
            msg.append("قبل التثبيت تُؤخذ نسخة احتياطية كاملة، "
                       "والبيانات (قواعد البيانات والإعدادات والصور) "
                       "لا تُمسّ إطلاقاً.")
            msg.append("وإن فشل فحص ما بعد التثبيت تُستعاد النسخة "
                       "السابقة تلقائياً.")
            if info.get("notes"):
                msg.append("")
                msg.append("ما في هذا التحديث:")
                msg.append(str(info["notes"])[:900])
            msg.append("")
            msg.append("المتابعة؟")
            if not ask(self, "\n".join(msg)):
                return

            prog = QtWidgets.QProgressDialog(
                "جارٍ التحديث…", "", 0, 0, self)
            prog.setWindowTitle("تحديث النظام")
            prog.setCancelButton(None)
            prog.setMinimumWidth(380)
            prog.show()
            QtWidgets.QApplication.processEvents()

            # 5.11.2: في خيطٍ جانبي — كان فحص التحديث يجمّد الواجهة 30 ثانية
            def work(box):
                return updater.apply_update(
                    path, allow_older=info["is_older"],
                    on_step=lambda m: box.__setitem__("msg", str(m)))

            res = self._run_update_bg(prog, work)
            self._update_done(res)
        except Exception as e:
            err(self, e)

    @staticmethod
    def _page_sections(screen):
        """أقسام الشاشة العليا (`TitledSections`) إن كانت — أو None.

        لا تُبنى شاشةٌ من أجلها: الكسولة غير المبنيّة بلا أقسام."""
        from ui.widgets.common import TitledSections
        if screen is None or (isinstance(screen, Lazy) and not screen.built):
            return None
        real = getattr(screen, "real", screen)
        try:
            for sec in real.findChildren(TitledSections):
                p = sec.parentWidget()
                while p is not None and p is not real \
                        and not isinstance(p, TitledSections):
                    p = p.parentWidget()
                if p is real and sec.docks:   # الأعلى: لا أقسامَ فوقها
                    return sec
        except (RuntimeError, AttributeError):
            pass
        return None

    def _mount_page_tabs(self, screen):
        """شريط أقسام الشاشة الظاهرة في رأس الصفحة بجانب «رجوع» (5.1.3).

        كان سطراً وحده فوق الشاشة («إصدار فاتورة · المعلّقات») يقتطع من
        جدول البنود. يُعاد شريط الشاشة المغادَرة إلى مكانه فيها أولاً —
        فإن هُدمت بعدُ هُدم معها، ولا يبقى في الرأس شريطٌ لشاشةٍ ذهبت.
        """
        old = self.__dict__.get("_page_sec")
        self._page_sec = None
        if old is not None:
            bar = old.bar
            try:
                self._ptabs_lay.removeWidget(bar)
                old.restore_bar()
            except RuntimeError:          # الشاشة هُدمت وشريطها هنا
                try:
                    bar.hide()
                    bar.setParent(None)
                except RuntimeError:
                    pass
        sec = self._page_sections(screen)
        if sec is not None:
            try:
                self._ptabs_lay.addWidget(sec.take_bar())
                self._page_sec = sec
            except RuntimeError:
                sec = None
        try:
            # قسمٌ واحد في خطة الحساب: لا شريط له في الرأس
            self.page_tabs.setVisible(sec is not None
                                      and not sec.bar.isHidden())
        except RuntimeError:
            pass

    def _tools_in(self, screen):
        """أدوات الشاشة ثم مقاس الشريط **قبل** أن يُرسم: كان يظهر باسم
        الشاشة الجديدة وأدوات السابقة لحظةً ثم يستقرّ (5.12.146)."""
        self._mount_screen_tools(screen)
        fit = getattr(self, "_subbar_fit", None)
        if fit is not None:
            fit.fit()
            self._subbar.layout().activate()

    @staticmethod
    def _show_added(w):
        """المضاف إلى صفٍّ ظاهر يُظهره Qt في الدورة التالية، فيُحسب الشريط
        بدونه ثم يقفز (5.12.146). وما أخفته شاشته عمداً يبقى مخفياً."""
        if w.parentWidget() is not None and w.isHidden() and not \
                w.testAttribute(QtCore.Qt.WA_WState_ExplicitShowHide):
            w.show()

    def _mount_screen_tools(self, screen):
        """يعرض أزرار الشاشة العامة في الشريط العلوي.

        كل شاشة قد توفّر `toolbar_widgets()` تُرجع أزرارها العامة،
        فتظهر بجوار «إغلاق الشاشة» — أوضح وأقرب لليد، ولا تزاحم
        محتوى الشاشة.
        """
        try:
            while self._tools_lay.count():
                it = self._tools_lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.setParent(None)
            real = getattr(screen, "real", screen)
            fn = getattr(real, "toolbar_widgets", None)
            widgets = fn() if callable(fn) else []
            for w in widgets or []:
                self._tools_lay.addWidget(w)
                self._show_added(w)
            self.screen_tools.setVisible(bool(widgets))
        except Exception:
            try:
                self.screen_tools.setVisible(False)
            except Exception:
                pass
        self._mount_title_tools(screen)

    def _mount_title_tools(self, screen):
        """أزرار الشاشة بجوار اسمها في الشريط العلوي (5.12.50) — من
        `title_widgets()`؛ وتُفرَّغ عند مغادرتها كأدوات «رجوع»."""
        lay = self.__dict__.get("_title_lay")
        if lay is None:
            return
        try:
            while lay.count():
                it = lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.setParent(None)
            real = getattr(screen, "real", screen)
            fn = getattr(real, "title_widgets", None)
            widgets = fn() if callable(fn) else []
            for w in widgets or []:
                lay.addWidget(w)
                self._show_added(w)
            self.title_tools.setVisible(bool(widgets))
        except Exception:
            try:
                self.title_tools.setVisible(False)
            except Exception:
                pass

    # ══════════ الربط مع الهيئة ══════════
    def _start_step(self, key):
        """زرّ خطوةٍ في قائمة الانطلاق (شاشة الترحيب) — يفتح مكانها."""
        if key == "identity":
            self.open_identity()
        elif key == "backup":
            self.open_backups()
        elif key == "link":
            self._open_link_dialog()
        else:
            title = {"opening": "تهيئة أرصدة أول المدة (تاريخ القطع)",
                     "first_doc": "مبيعات/مرتجعات"}.get(key)
            scr = self._find_screen(title) if title else None
            if scr is not None:
                self._goto(scr)
            else:
                info(self, "هذه الشاشة غير متاحة في خطة حسابك.")

    def make_shortcut(self):
        """اختصارٌ جديد على سطح المكتب بأيقونة البرنامج (5.12)."""
        from services import app_icon
        ok, msg = app_icon.make_desktop_shortcut()
        (info if ok else warn)(self, msg)

    def open_identity(self):
        """حوار هوية المصنع — وبعد الاعتماد تتبدّل الواجهة فوراً."""
        try:
            from ui.factory_identity_dialog import open_dialog
            dlg = open_dialog(self, self.user)
        except Exception as e:
            err(self, e)
            return
        if getattr(dlg, "applied", False):
            self.refresh_identity()

    @staticmethod
    def _app_title():
        """«نظام محاسبة مصنع الذهب — عيار 21»: بعيار المصنع الفعّال."""
        try:
            return kv.rename(config.APP_NAME)
        except Exception:
            return config.APP_NAME

    @classmethod
    def _bar_title(cls):
        """اسم النظام في الشريط العلوي: «نظام إدارة حسابات الذهب»."""
        return cls._app_title().split(" — ")[0]

    def _user_short(self):
        return str(self.user.get("full_name") or self.user["username"])

    def _factory_name(self):
        """اسم المصنع المعروض: المعتمد في «هوية المصنع» إن ضُبطت."""
        try:
            from services import branding
            if branding.current().get("custom"):
                return config.COMPANY_NAME
        except Exception:
            pass
        return tenant.factory_name()

    def _user_label(self):
        fac = self._factory_name()
        role = ("المدير العام" if self.is_super
                else f"المنشأة: {fac}" if fac else "")
        return self._user_short() + (f" — {role}" if role else "")

    def refresh_identity(self):
        """الاسم والشعار في الواجهة بعد تغيير الهوية (القوالب تقرؤها
        عند كل طباعة فلا تحتاج شيئاً)."""
        name = config.COMPANY_NAME
        try:
            self.welcome.refresh_identity()
        except Exception:
            pass
        if self.stack.currentIndex() == 0:
            self.crumb.setText(name)
            self._set_page_head(None)
        lbl = getattr(self, "_sb_fac", None)
        if lbl is not None:
            set_forms(lbl, [f"🏢 {name}"] if name else None)
            lbl.setToolTip(name)
        hu = getattr(self, "_hdr_user", None)
        if hu is not None:
            hu.setText(self._user_label())
        try:
            from services import tenant
            if tenant.get_all().get("factory_name") != name:
                tenant.update(factory_name=name)
        except Exception:
            pass

    def open_fatoora(self):
        """نافذة الربط والجاهزية — ثم يُحدَّث مؤشّرها في شريط الحالة."""
        try:
            from ui.fatoora_screen import open_dialog
            open_dialog(self, self.user)
        except Exception as e:
            err(self, e)
        self._tick_fatoora()

    LINK_OK, LINK_BAD = "#0F5A24", "#9A1414"

    def _tick_link(self):
        """5.12.99: حال الرابط (آخر فحصٍ للحارس) **لونُ اسم الحساب** وحده —
        أخضر يعمل · أحمر منقطع · وبلا رابطٍ مضبوط لونه العادي. بلا نصٍّ ولا
        تلميحٍ عن الرابط."""
        lab = getattr(self, "_sb_user", None)
        if lab is None:
            return
        try:
            from services import link_keeper
            st = link_keeper.route_state()
        except Exception:
            st = {}
        ok = None if not st else st.get("ok")
        css = "" if ok is None else "color:%s;" % (
            self.LINK_OK if ok else self.LINK_BAD)
        if lab.styleSheet() != css:
            lab.setStyleSheet(css)

    def _open_link_quick(self):
        """ثلاث نقرات على اسم الحساب ⇒ «فحص · تفعيل» (يعملان وحدهما)."""
        try:
            from ui.link_quick_dialog import LinkQuickDialog
            from ui.models_link_dialog import ModelsLinkDialog
            if ModelsLinkDialog.allowed(self, self.user):
                LinkQuickDialog(self, self.user).exec_()
        except Exception as e:
            err(self, e)
        self._tick_link()

    _open_link_dialog = _open_link_quick

    def _tick_fatoora(self):
        """مؤشّر الربط في شريط الحالة: الحكم نفسه بكلمتين ولونه."""
        lbl = getattr(self, "_sb_zatca", None)
        if lbl is None:
            return
        try:
            from services.fatoora import readiness
            with db(readonly=True) as conn:
                level, title, _d = readiness.verdict(conn)
        except Exception:
            return
        color = {"ok": "#0F5A24", "warn": "#8A5A00",
                 "fail": "#9A1414"}.get(level, "#555")
        mark = {"ok": "✓", "warn": "⚠", "fail": "✕"}.get(level, "…")
        set_forms(lbl, [f"🧾 {title}", f"🧾 الهيئة {mark}", f"🧾 {mark}"])
        css = f"color:{color};"
        if lbl.styleSheet() != css:
            lbl.setStyleSheet(css)
        lbl.setToolTip(f"الربط مع هيئة الزكاة والضريبة: {title}\nانقر لفتحه")

    # ══════════ شرح الشاشة المطويّ ══════════
    def _current_notes(self):
        from ui.widgets import declutter
        row = getattr(self, "_current_row", 0)
        if not (0 < row < len(self.screens)):
            return []
        return declutter.notes_in(self.screens[row])

    def _update_notes_btn(self):
        """يُظهر «ⓘ» حين يكون للشاشة شرحٌ مطويّ، وتلميحُه أوّلُه."""
        try:
            from ui.widgets import declutter
            notes = [] if declutter.showing() else self._current_notes()
            self.btn_notes.setVisible(bool(notes))
            if notes:
                self.btn_notes.setToolTip(
                    "شرح الشاشة — انقر لعرضه كاملاً\n\n" + notes[0])
            self._subbar_fit.fit()
            self._subbar.layout().activate()
        except Exception:
            pass

    def show_screen_notes(self):
        """يعرض شرح الشاشة كله في بطاقةٍ عائمة تُغلق بأي نقرة."""
        try:
            notes = self._current_notes()
            if not notes:
                return
            pop = QtWidgets.QFrame(self, QtCore.Qt.Popup)
            pop.setObjectName("notesPop")
            pop.setLayoutDirection(QtCore.Qt.RightToLeft)
            lay = QtWidgets.QVBoxLayout(pop)
            lay.setContentsMargins(16, 12, 16, 12)
            lay.setSpacing(8)
            from ui.widgets import declutter
            row = getattr(self, "_current_row", 0)
            head = declutter.title_in(self.screens[row]) or self.crumb.text()
            title = QtWidgets.QLabel("ⓘ  " + head)
            title.setWordWrap(True)
            title.setObjectName("notesPopTitle")
            lay.addWidget(title)
            for t in notes:
                lbl = QtWidgets.QLabel("•  " + t)
                lbl.setObjectName("notesPopText")
                lbl.setWordWrap(True)
                lbl.setTextInteractionFlags(
                    QtCore.Qt.TextSelectableByMouse)
                lay.addWidget(lbl)
            width = min(560, max(360, self.width() // 2))
            pop.setFixedWidth(width)
            lay.activate()
            pop.setFixedHeight(max(lay.heightForWidth(width),
                                   lay.minimumSize().height()))
            btn = self.btn_notes
            at = btn.mapToGlobal(QtCore.QPoint(btn.width() - pop.width(),
                                               btn.height() + 4))
            scr = QtWidgets.QApplication.desktop().availableGeometry(btn)
            at.setX(max(scr.left() + 8,
                        min(at.x(), scr.right() - pop.width() - 8)))
            pop.move(at)
            pop.show()
            self._notes_pop = pop
        except Exception as e:
            err(self, e)

    def _set_show_notes(self, on):
        try:
            from ui.widgets import declutter
            declutter.set_showing(bool(on), self.user.get("username"))
            self._update_notes_btn()
        except Exception as e:
            err(self, e)

    # إعادة قراءة الشاشة عند العودة إليها تُتخطّى إن لم يتغيّر شيء في
    # البيانات منذ آخر قراءة — ما لم يمضِ عليها هذا القدر (ثوانٍ)
    STALE_AFTER = 120

    @staticmethod
    def _mark_read(scr):
        """تُختم الشاشة ببصمة البيانات التي قُرئت عليها."""
        try:
            import time as _t
            from database.database import data_token
            scr._seen_data = (data_token(), _t.monotonic())
        except Exception:
            pass

    def _schedule_refresh(self):
        """طلب تحديث الشاشة الظاهرة — **مرةً واحدة** مهما تكرّر الطلب.

        التنقّل السريع بين الشاشات كان يُصفّ تحديثاً لكل نقرة، فتُقرأ
        القاعدة خمس مرات لشاشةٍ واحدة تظهر في الآخر — وتبيضّ النافذة
        حتى تنتهي. الآن المؤقّت يُعاد ضبطه مع كل نقرة، فلا يُحدَّث إلا
        ما استقرّ عليه المستخدم."""
        t = self.__dict__.get("_rf_timer")
        if t is None:
            t = QtCore.QTimer(self)
            t.setSingleShot(True)
            t.setInterval(60)
            t.timeout.connect(lambda: self._refresh_current(force=False))
            self._rf_timer = t
        t.start()

    def _refresh_current(self, force=True):
        """يحدّث الشاشة الظاهرة حالياً، بحماية من أي استثناء.

        `force=False` (العودة إلى شاشةٍ حيّة): تُتخطّى القراءة إن لم يتغيّر
        في البيانات شيء منذ آخر قراءةٍ لها، ولم يمضِ عليها `STALE_AFTER`.
        وF5 والمظهر يُجبرانها دائماً."""
        try:
            row = getattr(self, "_current_row", 0)
            if not (0 <= row < len(self.screens)):
                return
            scr = self.screens[row]
            fn = getattr(scr, "refresh", None)
            if not callable(fn):
                return
            if isinstance(scr, Lazy) and not scr.built:
                force = True          # شاشةٌ تُبنى الآن: تُقرأ دائماً
            if not force:
                import time as _t
                from database.database import data_token, in_transaction
                seen = getattr(scr, "_seen_data", None)
                if seen is not None and not in_transaction() \
                        and seen[0] == data_token() \
                        and _t.monotonic() - seen[1] < self.STALE_AFTER:
                    return            # لا جديد تحتها — تظهر كما تُركت
            fn()
            self._mark_read(scr)
        except Exception:
            pass          # فشل التحديث لا يُجمّد النظام

    def _forget_reads(self):
        """تغيّرت الألوان: كل شاشةٍ مفتوحة تُعاد قراءتها عند زيارتها القادمة
        ولو لم يتغيّر في البيانات شيء — فلا يبقى فيها صفٌّ بلونٍ قديم."""
        for scr in self.screens:
            if getattr(scr, "_seen_data", None) is not None:
                scr._seen_data = None

    def _goto(self, screen):
        """ينتقل إلى شاشة معيّنة ويفتح مجموعتها إن كانت مطوية."""
        if screen not in self.screens:
            return
        node = self._items.get(screen)
        if node is not None:
            # 5.12.7: المجموعة لا تنفتح في القائمة — تُظلَّل وحدها
            self.sidebar.setCurrentItem(node)
        self.switch(self.screens.index(screen))

    def open_by_title(self, title, after=None):
        """اختصارٌ من شاشةٍ إلى أخرى (5.3.2): يفتح الشاشة بعنوانها في
        القائمة، ثم يُجري `after(screen)` عليها بعد بنائها (فتح سند قبض،
        أو لوحة صناديق الكسر)."""
        target = self._find_screen(title)
        if target is None:
            try:
                self.toast(f"«{title}» غير متاحة لهذا المستخدم")
            except Exception:
                pass
            return
        self._goto(target)
        if after is not None:
            def _run():
                try:
                    after(getattr(target, "real", target))
                except Exception:
                    pass
            QtCore.QTimer.singleShot(0, _run)

    # الشاشة بهويّتها الثابتة لا باسمها في القائمة (5.3.8): القائمة تُخصَّص
    # (إعادة تسمية · ترتيبٌ محفوظ من إصدارٍ أقدم) فيختلف الاسم الظاهر
    _SHORTCUT_ATTR = {
        "لوحة التحكم": "dashboard_screen",
        "سندات قبض/صرف": "vouchers_screen",
        "مبيعات/مرتجعات": "sales_screen",
        "القيود اليومية": "journal_screen",
        "كشف حساب": "gl_screen",
        "الوارد من التصنيع": "production_screen",
    }

    def _find_screen(self, title):
        attr = self._SHORTCUT_ATTR.get(title)
        scr = getattr(self, attr, None) if attr else None
        if scr is not None and scr in self.screens:
            return scr
        for scr, node in self._items.items():
            if node is None:
                continue
            if (str(node.data(0, NAV_KEY_ROLE) or "").strip() == title
                    or node.text(0).strip() == title):
                return scr
        for scr in self.screens:              # بعنوانه الأصلي في الغلاف
            if isinstance(scr, Lazy) and \
                    (scr.__dict__.get("_title") or "") == title:
                return scr
        return None

    def open_subledger(self, entity_type):
        """من لوحة التحكم: يفتح كشف أرصدة الأستاذ المساعد على الفئة —
        أو على أي حسابٍ رئيسي في الدليل (acc:<id>) (5.12.7)."""
        scr = getattr(self, "subledger_screen", None)
        if scr is None:
            return
        self._goto(scr)
        # الشاشة تُبنى عند الانتقال إليها — الفئة بعد اكتمال بنائها
        QtCore.QTimer.singleShot(
            0, lambda: self._open_subledger_now(entity_type))

    def _open_subledger_now(self, key):
        try:
            scr = self.subledger_screen
            real = getattr(scr, "real", scr)
            fn = getattr(real, "open_key", None)
            if callable(fn):
                fn(key)
        except Exception:
            pass

    # أسماء الشاشات في رسالة «غير متاحة في هذا الحساب» (5.12.144)
    _EDIT_NAMES = {
        "invoices": "مبيعات/مرتجعات", "vouchers": "سندات قبض/صرف",
        "work_orders": "الوارد من التصنيع", "fixing_ops": "التسكير",
        "purchases": "المشتريات الضريبية",
        "set_purchases": "المشتريات الضريبية",
        "mfg_salaries": "رواتب العمال والإدارة",
        "workshop_losses": "تسوية فواقد الورشة",
        "manual": "القيود اليومية", "entry": "القيود اليومية"}

    def open_document_for_edit(self, source_table, source_id, entry_id=None):
        """التعمق المستندي الشامل: يفتح الشاشة الأصلية لأي عملية معبّأة
        ببياناتها استعداداً للتعديل.

        5.12.144: `entry_edit.resolve` وحده يقرّر أين تُعدَّل العملية —
        وما لا شاشة له يُعدَّل قيده نفسه في مكانه، وما لا يُعدَّل نظاماً
        يُقال سببه وطريق تصحيحه قبل فتحه."""
        try:
            with db(readonly=True) as conn:
                key, doc_id, _eid = entry_edit.resolve(
                    conn, source_table, source_id, entry_id)
                target = self.edit_targets.get(key)
                if key == "invoices":
                    target = self._invoice_target(conn, doc_id) or target
        except Exception as e:                       # noqa: BLE001
            err(self, e)
            return
        if key == "melting_ops":
            self._edit_in_dialog(doc_id)
            return
        if key == "wo_adjust" and (target is None
                                   or target[0] not in self.screens):
            from ui.wo_adjust_dialog import WorkOrderAdjustDialog
            try:
                WorkOrderAdjustDialog(self, doc_id, self.user).exec_()
            except Exception as e:                   # noqa: BLE001
                err(self, e)
            return
        if target is None or target[0] not in self.screens:
            # كانت تُضغط «تعديل» فلا يحدث شيء: الشاشة ليست في هذا الحساب
            err(self, f"تعديل هذه العملية من شاشة «{self._EDIT_NAMES.get(key, key)}»"
                      " — وهي غير مفعّلة في هذا الحساب.\nيفعّلها المدير"
                      " العام من «الحسابات والإيقاف».")
            return
        screen, loader = target
        self._goto(screen)
        # التحميل مؤجَّل لدورة أحداث لاحقة: `_goto` يبني الشاشة ويجدول
        # تحديثها، والتحميل الفوري يسبق البناء فيضيع — ثم يمسح التحديث
        # ما حُمِّل. التأجيل يجعل الترتيب: بناء ← تحديث ← تحميل.
        QtCore.QTimer.singleShot(
            0, lambda: self._load_doc_now(screen, loader, doc_id))

    def _invoice_target(self, conn, invoice_id):
        """شاشة الفاتورة بنوعها — والضريبية يُقال قفلُها قبل فتحها."""
        from models import invoices as _inv
        from models import tax_invoices as _ti
        # 5.12.83: الفاتورة العادية من شاشة المبيعات الضريبية تُعدَّل
        # هناك — أسطرها بطريقة تسعيرها
        if _ti.is_plain(conn, invoice_id):
            scr = getattr(self, "tax_sales_screen", None)
            return (scr, "load_plain") if scr is not None else None
        # 5.5: الفاتورة الضريبية لا تُعدَّل — يُقال ذلك قبل فتحها لا
        # بعد أن يعدّل المستخدم أسطرها ثم يُرفض حفظه
        _ti.guard(conn, invoice_id, "تعديل")
        r = conn.execute("SELECT * FROM invoices WHERE id=?",
                         (invoice_id,)).fetchone()
        # 5.12.74: فاتورة المشتريات ومرتجعها تُفتح في شاشتها
        scr = getattr(self, "purchase_inv_screen", None)
        if r is not None and _inv.trade_of(r) == "purchase" and \
                scr is not None:
            return scr, "load_invoice"
        return None

    def _edit_in_dialog(self, doc_id):
        """سند الصب: شاشته ليست في القائمة — تُفتح في نافذةٍ تُغلق بعد
        الحفظ."""
        try:
            from ui.doc_host_dialog import DocHostDialog
            from ui.melting_screen import MeltingScreen
            dlg = DocHostDialog(self, MeltingScreen(self.user),
                                "تعديل سند الصب والتصفية")
            dlg.open_doc(doc_id)
            now = self._current_page()
            if isinstance(now, QtWidgets.QScrollArea):
                now = now.widget()
            fn = getattr(getattr(now, "real", now), "refresh", None)
            if callable(fn):
                fn()
        except Exception as e:                       # noqa: BLE001
            err(self, e)

    def _load_doc_now(self, screen, loader, source_id):
        """يحمّل المستند بعد اكتمال بناء الشاشة وتحديثها."""
        try:
            real = getattr(screen, "real", screen)
            fn = getattr(real, loader, None)
            if callable(fn):
                fn(source_id)
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  عيار المصنع
    # ══════════════════════════════════════════════════════════════

    def _change_karat(self):
        """يبدّل وحدة عرض وإدخال الأوزان في النظام كله.

        **لا يُكتب رقم واحد في قاعدة البيانات**: القيد يبقى بمكافئ
        عيار 18، والعيار المختار وحدةُ قراءة وكتابة في الواجهة فقط.
        لذلك التبديل قابل للرجوع في أي لحظة بلا أي أثر على الأرصدة.

        الشاشة الحالية تُعاد بناؤها بالعيار الجديد. وبقية الشاشات
        تُبنى عند فتحها أصلاً (شاشة واحدة حيّة في كل لحظة) فتقرأ
        العيار الجديد تلقائياً.
        """
        try:
            k = self.karat_box.currentData()
            cur = kv.active()
            if k is None or int(k) == cur:
                return
            if not ask(self,
                       f"تحويل البرنامج إلى عيار {k}؟\n\n"
                       f"• كل القيود والأرصدة والمخزون والفواتير وصناديق "
                       f"الكسر والتقارير والقوالب تُعرض وتُدخل وتُطبع "
                       f"بمكافئ عيار {k}.\n"
                       "• المبالغ النقدية لا تتغيّر إطلاقاً، والأجر "
                       "للجرام يتعدّل ليبقى إجمالي الأجور كما هو.\n"
                       "• التبديل آمن وقابل للرجوع في أي لحظة: الأرصدة "
                       "نفسها لا تتغيّر، وتُقرأ بالعيار الجديد.\n\n"
                       "أي إدخال لم يُرحَّل في الشاشة المفتوحة سيُفقد."):
                idx = self.karat_box.findData(cur)
                self.karat_box.blockSignals(True)
                if idx >= 0:
                    self.karat_box.setCurrentIndex(idx)
                self.karat_box.blockSignals(False)
                return
            kv.set_active(k, self.user.get("username"))
            # عنوان النظام يحمل عيار المصنع
            self.setWindowTitle(self._app_title())
            tl = getattr(self, "_title_lbl", None)
            if tl is not None:
                tl.setText(self._bar_title())
            # الوحدة الجديدة للنظام كله: عيار صندوق الكسر في المبيعات
            # والتوريد يتبعها من الآن (يُنسى آخر اختيارٍ بالعيار القديم)
            for _pref in ("sales_scrap_karat", "supply_scrap_karat"):
                save_pref(_pref, "", self.user.get("username"))
            try:
                with db() as conn:
                    log_action(conn, self.user.get("username"), "update",
                               "app_settings", None, f"factory_karat={k}")
            except Exception:
                pass
            row = getattr(self, "_current_row", 0)
            if row > 0:
                scr = self.screens[row]
                rel = getattr(scr, "release", None)
                if callable(rel):
                    rel()
                self._current_row = 0
                self.switch(row)
            info(self, f"أصبح البرنامج على عيار {k}: كل القيود والأرصدة "
                       f"والمخزون والتقارير بمكافئ عيار {k}.")
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  السنوات المالية (5.9) — زرّ «السنة»: لكل سنةٍ حساباتها
    # ══════════════════════════════════════════════════════════════

    def _year_button(self):
        b = QtWidgets.QToolButton()
        b.setObjectName("yearBtn")
        b.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        b.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                        QtWidgets.QSizePolicy.Fixed)
        m = QtWidgets.QMenu(b)
        m.aboutToShow.connect(lambda: self._fill_year_menu(m))
        b.setMenu(m)
        self._year_btn = b
        self._refresh_year_button()
        return b

    def _refresh_year_button(self):
        b = getattr(self, "_year_btn", None)
        if b is None:
            return
        from services import work_year
        from models import fiscal_years
        y = work_year.year()
        closed = False
        try:
            with db(readonly=True) as c:
                closed = fiscal_years.is_closed(c, y)
        except Exception:
            pass
        b.setText(f"📅 {y}" + ("🔒" if closed else ""))
        b.setToolTip(
            f"السنة المالية التي تعمل فيها: {y}"
            + (" — مُقفلة (للعرض والكشوف)" if closed else "")
            + "\nاضغط لتبديل السنة، أو لبدء سنةٍ جديدة مستقلة."
            "\nكل سنةٍ جديدة تبدأ ببياناتٍ جديدة وأرصدةٍ افتتاحية تُدخلها أنت.")
        past = not work_year.is_current()
        b.setStyleSheet(
            "QToolButton#yearBtn{font-weight:bold;padding:3px 6px;"
            "border-radius:6px;" + ("color:#FFFFFF;background:#A33131;"
                                    if past else "") + "}")

    def _fill_year_menu(self, m):
        from services import work_year, year_db, tenant_db
        from models import fiscal_years
        m.clear()
        try:
            ys = year_db.all_years()
            with db(readonly=True) as c:
                nxt = fiscal_years.next_to_close(c)
                last = fiscal_years.closed_through(c)
        except Exception as e:
            err(self, e)
            return
        fresh_now = tenant_db.active_year()
        fresh = {y["year"] for y in ys if y["fresh"]}
        cur = work_year.year()
        t = m.addAction("السنة المالية التي تعمل فيها:")
        t.setEnabled(False)
        for y in reversed(ys):
            a = m.addAction(
                f"{y['year']}"
                + ("   ✦ مستقلة" if y["fresh"] else
                   ("   🔒 مُقفلة" if y["closed"] else "   مفتوحة"))
                + ("   (الجارية)" if y["current"] else ""))
            a.setCheckable(True)
            a.setChecked(y["year"] == cur)
            a.triggered.connect(
                lambda _=False, yy=y["year"]: self._switch_year(yy))
        m.addSeparator()
        # 5.11: سنةٌ جديدة مستقلة — بياناتٌ جديدة وأرصدةٌ افتتاحية يدوية
        new_y = (ys[-1]["year"] + 1) if ys else work_year.today().year + 1
        m.addAction(f"✦ بدء سنة {new_y} جديدة مستقلة — بأرصدةٍ افتتاحية "
                    f"تُدخلها أنت…").triggered.connect(
            lambda _=False, yy=new_y: self._start_year(yy))
        # الإقفال داخل قاعدة السنة المفتوحة — ولا تُقفل من الرئيسية سنةٌ مستقلة
        if nxt is not None and (fresh_now or nxt not in fresh):
            m.addAction(f"🔒 إقفال سنة {nxt}…").triggered.connect(
                lambda _=False, yy=nxt: self._close_year(yy))
        if last is not None and self.is_super:
            m.addAction(f"🔓 إعادة فتح سنة {last} للتصحيح…").triggered.connect(
                lambda _=False, yy=last: self._reopen_year(yy))
        m.addSeparator()
        m.addAction("ℹ كيف تعمل السنوات المالية؟").triggered.connect(
            self._years_help)

    def _release_screens(self):
        """تُهدم الشاشات المبنيّة — وكلٌّ تحفظ مسوّدتها عند إغلاقها."""
        row = getattr(self, "_current_row", 0)
        for r in list(self.__dict__.get("_alive", [])) + [row]:
            if r and r > 0:
                rel = getattr(self.screens[r], "release", None)
                if callable(rel):
                    try:
                        rel()
                    except Exception:
                        pass
        self.__dict__["_alive"] = []
        self.__dict__["_history"] = []

    def _rebuild_screens(self):
        """بعد تبديل السنة: تُهدم الشاشات المبنيّة فتُبنى بفترات السنة الجديدة،
        والشاشة الحالية تُعاد في مكانها."""
        row = getattr(self, "_current_row", 0)
        self._release_screens()
        if row > 0:
            self._current_row = 0
            self.switch(row)

    def _switch_year(self, y):
        """تبديل السنة — وللسنة المستقلة قاعدتها: يُنقل البرنامج إليها."""
        from services import work_year, year_db
        y = int(y)
        if y == work_year.year():
            return
        # 5.12.80: ما لم يُرحَّل في الشاشات يُحفظ مسوّدةً في **سنته** قبل
        # الانتقال. كانت الشاشات تُغلق بعد تبديل القاعدة فتُكتب مسوّدة فاتورة
        # 2026 في ملف 2027 — وتُستعاد فيها بمعرّفات أطقمٍ من سنةٍ أخرى
        try:
            from ui.widgets.draft_keeper import flush_all
            flush_all()
        except Exception:
            pass
        self._release_screens()
        try:
            from services import drafts as _drafts
            _drafts.flush(3.0)
        except Exception:
            pass
        try:
            moved = year_db.activate(y)
            if moved:
                from services import login_flow
                from ui.widgets.common import run_bg
                ok, _r, e = run_bg(login_flow.bootstrap_tenant_db, self,
                                   f"جارٍ فتح سنة {y}…", timeout=120)
                if e is not None:
                    raise e
            with db() as c:
                work_year.set_year(c, self.user.get("username"), y)
        except Exception as e:
            # 5.12.95: تعذّر فتح السنة ⇐ يبقى البرنامج (ورابطه) على سنته —
            # كانت القاعدة تتبدّل والزرّ يقول السنة السابقة
            try:
                year_db.activate(work_year.year())
            except Exception:
                pass
            err(self, e)
            self._rebuild_screens()        # الشاشة الحالية تعود في مكانها
            return
        self._refresh_year_button()
        self._rebuild_screens()

    def _close_year(self, y):
        if not (self.is_super or self.user.get("role_local", "accountant")
                == "accountant"):
            err(self, "إقفال السنة للمحاسب أو المدير العام")
            return
        from ui.year_dialog import YearCloseDialog
        dlg = YearCloseDialog(self, self.user, y)
        if dlg.exec_() == QtWidgets.QDialog.Accepted and dlg.result_data:
            self._switch_year(dlg.result_data["next"])
        self._refresh_year_button()

    def _start_year(self, y):
        if not (self.is_super or self.user.get("role_local", "accountant")
                == "accountant"):
            err(self, "بدء سنةٍ جديدة للمحاسب أو المدير العام")
            return
        from ui.year_dialog import YearStartDialog
        dlg = YearStartDialog(self, self.user, y)
        if dlg.exec_() == QtWidgets.QDialog.Accepted and dlg.started:
            self._switch_year(dlg.started)

    def _reopen_year(self, y):
        from models import fiscal_years
        if not ask(self, f"إعادة فتح سنة {y} للتصحيح؟\n\n"
                         f"• تُفتح سنة {y} وحدها للتعديل (وما قبلها يبقى مقفلاً).\n"
                         f"• بعد التصحيح أقفلها من جديد من زرّ «السنة» — "
                         "فيُرحَّل ما تغيّر من نتيجتها فقط."):
            return
        try:
            with db() as c:
                fiscal_years.reopen_year(c, y, self.user.get("username"))
        except Exception as e:
            err(self, e)
            return
        info(self, f"فُتحت سنة {y} للتصحيح. أقفلها من جديد من زرّ «السنة» "
                   "بعد الانتهاء.")
        self._refresh_year_button()

    def _years_help(self):
        info(self,
             "السنوات المالية\n\n"
             "• اختر السنة من زرّ «📅 السنة» فتعرض كل الشاشات حسابات تلك السنة.\n"
             "• «✦ بدء سنة جديدة مستقلة»: تبدأ السنة ببياناتٍ جديدة — لا قيود ولا "
             "فواتير ولا أرصدة، وأرقام فواتيرها وسنداتها من 1. ينتقل إليها "
             "التعريف وحده: شجرة الحسابات والعملاء والموردون والجهات والموظفون "
             "والمستخدمون والإعدادات.\n"
             "• ثم تُدخل الأرصدة الافتتاحية بنفسك: النقدية من «الأرصدة الافتتاحية»، "
             "والذهب والمخزون من «أرصدة المخزون الافتتاحية» (وزن وأجور · أرقام "
             "تشغيل · عيارات).\n"
             "• كل سنةٍ مستقلةٌ عن الأخرى ومحفوظةٌ كاملة: ارجع إليها من الزرّ نفسه "
             "متى شئت. ودليل الموديلات بصوره وأعمار الموديلات وربحيتها محفوظةٌ "
             "عبر السنوات، وبيانات الطقم تظهر وحدها بباركوده.\n"
             "• «إقفال سنة …» بعد انتهائها: تُصفَّر الإيرادات والمصروفات وتُقفل "
             "السنة فلا يُضاف فيها شيءٌ ولا يُعدَّل.\n"
             "• الزرّ أحمر حين تعمل في سنةٍ غير الجارية — تنبيهٌ ألّا تُسجَّل "
             "عملياتٌ في سنةٍ لم تقصدها.")

    # ══════════════════════════════════════════════════════════════
    #  المظهر ومقاس الخط
    # ══════════════════════════════════════════════════════════════

    def _view_menu_button(self):
        """زر «عرض» وقائمته: المظهر · مقاس الخط · البحث · ترتيب القائمة.

        التبديل فوريّ بلا إعادة تشغيل: Qt يعيد رسم كل النوافذ المفتوحة
        عند تغيير ورقة الأنماط، فيرى المستخدم أثر اختياره في اللحظة
        نفسها ويعدل عنه إن لم يعجبه.
        """
        btn = QtWidgets.QToolButton()
        btn.setText("⚙ عرض")
        btn.setToolTip("المظهر (فاتح/ليلي) · مقاس الخط · البحث الموحّد")
        btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        menu = QtWidgets.QMenu(btn)

        # ══ هوية المصنع — أول بندٍ: كل مصنعٍ باسمه وشعاره ══
        a_id = menu.addAction("🏢 هوية المنشأة — الشعار والاسم والعنوان"
                              " والسجل…")
        f = a_id.font()
        f.setBold(True)
        a_id.setFont(f)
        a_id.triggered.connect(self.open_identity)
        a_bk = menu.addAction("♻ النسخ الاحتياطية والاسترجاع (آخر 20)…")
        a_bk.triggered.connect(self.open_backups)
        # 5.12: أيقونة البرنامج الجديدة على سطح المكتب (اختصارٌ جديد)
        a_lnk = menu.addAction("🖥 اختصار على سطح المكتب بالأيقونة الجديدة")
        a_lnk.triggered.connect(self.make_shortcut)
        # ══ الربط مع الهيئة ══
        a_zatca = menu.addAction("🧾 الربط مع هيئة الزكاة والضريبة "
                                 "(الفوترة الإلكترونية)…")
        a_zatca.setFont(f)
        a_zatca.triggered.connect(self.open_fatoora)
        # ══ 5.12.110: نوع الفواتير المعتمد — مفصّلة أو مختصرة لكل الشاشات ══
        m_inv = menu.addMenu("🧾 نوع الفواتير المعتمد")
        self._inv_acts = {}
        for key, label in (
                ("full", "مفصّلة — كل الخانات والأعمدة"),
                ("brief", "مختصرة — الباركود والعدد والوزن والعيار والأجر")):
            a = m_inv.addAction(label)
            a.setCheckable(True)
            a.triggered.connect(
                lambda _c=False, k=key: self._set_doc_layout(k))
            self._inv_acts[key] = a
        m_inv.aboutToShow.connect(self._sync_doc_layout)
        # 5.12.113: الاختيار من هنا وحده — لا خانة له في الشاشات
        try:
            from ui import doc_layout
            doc_layout.unify(self.user.get("username", ""))
        except Exception:                            # noqa: BLE001
            pass
        self._sync_doc_layout()
        # ══ 5.12.110: باركود 00010/0010 — فصل (حسابٌ وفاتورةٌ مستقلة) أو عام ══
        m_bulk = menu.addMenu("🏷 باركود 00010/0010")
        self._bulk_acts = {}
        for key, label in (
                ("split", "فصل — حسابٌ مخصّص «ايطالي / نواعم» وفاتورةٌ مستقلة"),
                ("general", "عام — مع الأطقم في الحساب المختار، بلا حسابٍ"
                            " مخصّص ولا فاتورةٍ مفصولة")):
            a = m_bulk.addAction(label)
            a.setCheckable(True)
            a.triggered.connect(
                lambda _c=False, k=key: self._set_bulk_mode(k))
            self._bulk_acts[key] = a
        m_bulk.aboutToShow.connect(self._sync_bulk_mode)
        self._sync_bulk_mode()
        menu.addSeparator()

        cur_theme = theme.current_theme()
        m_theme = menu.addMenu("🎨 المظهر")
        gt = QtWidgets.QActionGroup(menu)
        gt.setExclusive(True)
        for key, label, _tk in theme.THEMES:
            a = m_theme.addAction(label)
            a.setCheckable(True)
            a.setChecked(key == cur_theme)
            gt.addAction(a)
            a.triggered.connect(lambda _c=False, k=key: self._set_theme(k))

        # ══ 5.12.145: لوحات السندات وشريط الفواتير — فنية أو كما كانت ══
        m_art = menu.addMenu("🖼 اللوحات والأشرطة")
        self._art_acts = {}
        for key, label in (
                (False, "عادية — كما كانت"),
                (True, "فنية — ألوانٌ صافية فاتحة ورسومٌ للذهب والنقد")):
            a = m_art.addAction(label)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, k=key: self._set_art(k))
            self._art_acts[key] = a
        m_art.aboutToShow.connect(self._sync_art)
        self._sync_art()

        # 5.12.97: على شاشة لمسٍ وحدها — متى تظهر لوحة المفاتيح
        from ui.widgets import touch as _touch
        if _touch.active():
            m_kb = menu.addMenu("⌨ لوحة المفاتيح عند اللمس")
            gk = QtWidgets.QActionGroup(menu)
            gk.setExclusive(True)
            now = _touch.KeyboardLift.pref()
            for key, label in (
                    ("auto", "تلقائي — إن لم تكن للجهاز لوحة مفاتيح"),
                    ("always", "تظهر دائماً عند لمس خانة"),
                    ("never", "لا تظهر")):
                a = m_kb.addAction(label)
                a.setCheckable(True)
                a.setChecked(key == now)
                gk.addAction(a)
                a.triggered.connect(
                    lambda _c=False, k=key: save_pref(_touch.PREF, k))

        cur_scale = theme.current_scale()
        m_font = menu.addMenu("🔠 مقاس الخط")
        gf = QtWidgets.QActionGroup(menu)
        gf.setExclusive(True)
        for val, label in theme.SCALES:
            a = m_font.addAction(f"{label}  ({int(val * 100)}%)")
            a.setCheckable(True)
            a.setChecked(abs(val - cur_scale) < 0.01)
            gf.addAction(a)
            a.triggered.connect(lambda _c=False, v=val: self._set_scale(v))

        # ══ الخط والتأثيرات ══
        from ui import fonts as _fonts
        from ui.widgets import effects as _fx
        m_fam = menu.addMenu("🔤 الخط")
        gfam = QtWidgets.QActionGroup(menu)
        gfam.setExclusive(True)
        cur_fam = _fonts.current_choice()
        for key, label in _fonts.CHOICES:
            a = m_fam.addAction(label)
            a.setCheckable(True)
            a.setChecked(key == cur_fam)
            gfam.addAction(a)
            a.triggered.connect(lambda _c=False, k=key: self._set_font(k))
        a_fx = menu.addAction("✨ التأثيرات الحديثة (ظلال البطاقات)")
        a_fx.setCheckable(True)
        a_fx.setChecked(_fx.enabled())
        a_fx.toggled.connect(self._set_effects)
        # ══ مكتبة الواجهات الحديثة (4.69) ══
        # تُختار المكوّنات مرةً عند الإقلاع، فالتبديل يُطبّق في التشغيل
        # التالي. ونسخة EXE بُنيت قبل المكتبة تعرض الخيار وتقول ما ينقصها.
        from ui import kit as _kit
        a_kit = menu.addAction(
            "🧩 الواجهة الحديثة (QFluentWidgets)" if _kit.ACTIVE
            or not _kit.preferred()
            else "🧩 الواجهة الحديثة — تحتاج بناء EXE جديداً")
        a_kit.setCheckable(True)
        a_kit.setChecked(_kit.preferred())
        a_kit.setToolTip(_kit.REASON or "مفعّلة")
        a_kit.toggled.connect(self._set_fluent)
        from ui.widgets import declutter as _dc
        a_notes = menu.addAction("📝 إظهار العناوين والملاحظات التوضيحية")
        a_notes.setCheckable(True)
        a_notes.setChecked(_dc.showing())
        a_notes.toggled.connect(self._set_show_notes)

        # ══ وجهة رمز QR على الفاتورة ══
        # القرار ليس تجميلياً: الرابط السحابي يفتحه العميل من بيته،
        # والمحلي لا يفتحه إلا من على شبكة المصنع. فمن يريد أن يرى
        # عميله الصفحة يحتاج السحابة، ومن يريد ألا يخرج شيء من المصنع
        # يقصره على الشبكة.
        # 5.12.111: رمز QR لصور الموديلات في قالب «المبيعات والمرتجع» —
        # مخفيٌّ افتراضاً، وهذا البند يُظهره أو يخفيه
        self._a_pqr = menu.addAction("🖼 رمز QR للصور في قالب المبيعات"
                                     " والمرتجع")
        self._a_pqr.setCheckable(True)
        self._a_pqr.setToolTip("✓ ظاهر في الفاتورة المطبوعة — بلا علامة: مخفي")
        self._a_pqr.triggered.connect(self._set_print_qr)
        menu.aboutToShow.connect(self._sync_print_qr)
        self._sync_print_qr()
        m_qr = menu.addMenu("🔗 رمز QR على الفاتورة")
        gq = QtWidgets.QActionGroup(menu)
        gq.setExclusive(True)
        cur_qr = self._qr_mode()
        for key, label in (
                ("auto", "تلقائي — السحابة ثم الشبكة المحلية"),
                ("cloud", "السحابة فقط (يفتحه العميل من أي مكان)"),
                ("lan", "الشبكة المحلية فقط (لا يخرج شيء للإنترنت)"),
                ("off", "بلا رمز")):
            a = m_qr.addAction(label)
            a.setCheckable(True)
            a.setChecked(key == cur_qr)
            gq.addAction(a)
            a.triggered.connect(lambda _c=False, k=key: self._set_qr_mode(k))
        m_qr.addSeparator()
        a_diag = m_qr.addAction("🩺 لماذا لم يظهر الرمز؟ (فحص)")
        a_diag.triggered.connect(self._qr_diagnose)
        a_use = m_qr.addAction("📊 المساحة السحابية المستعملة…")
        a_use.triggered.connect(self._qr_usage)
        a_clean = m_qr.addAction("🧹 حذف صفحات الفواتير القديمة…")
        a_clean.triggered.connect(self._qr_purge)

        menu.addSeparator()
        a_find = menu.addAction("🔍 بحث موحّد…        Ctrl+K")
        a_find.triggered.connect(self.open_palette)
        a_tf = menu.addAction("🔎 بحث في الجدول…     Ctrl+F")
        a_tf.triggered.connect(self.search_table)
        a_keys = menu.addAction("⌨ الاختصارات…         F1")
        a_keys.triggered.connect(self.show_shortcuts)
        a_nav = menu.addAction("↺ إعادة القائمة الجانبية لترتيبها الأصلي")
        a_nav.triggered.connect(self.reset_nav_layout)

        btn.setMenu(menu)
        self._view_menu = menu          # مرجع يمنع جمعه مبكّراً
        return btn

    # ══ 5.12.145: «اللوحات والأشرطة» — فنية أو عادية ══
    def _sync_art(self):
        from ui.widgets import art_strip
        on = art_strip.art_on()
        for k, a in getattr(self, "_art_acts", {}).items():
            a.setChecked(k == on)

    def _dress(self):
        """5.12.148: ألوان البرنامج كله «فنية» (فاتحةٌ صافية) أو كما كانت.

        يُعاد تطبيق النمط حين يتغيّر الاختيار وحده — وعند الدخول قبل أن
        تُبنى الشاشات، فلا كلفة."""
        from ui.widgets import art_look, art_strip
        try:
            want = art_strip.art_on()
            art_look.remember(want and not theme.is_dark())
            if want != art_look.on():
                art_look.set_on(want)
                theme.apply(QtWidgets.QApplication.instance())
                if hasattr(self, "_items"):
                    self._apply_nav_icons()
        except Exception:                            # noqa: BLE001
            pass

    def _set_art(self, on):
        """ألوان البرنامج كله، واسم كل شاشة، والسندات والمبيعات والمشتريات —
        والمفتوح في الحال، و«عادية» تعيد كل شيءٍ في كل مكان كما كان."""
        from ui.widgets import art_strip
        try:
            art_strip.set_art(on, self.user.get("username", ""))
            self._dress()
            cur = self.screens[self._current_row]
            self._apply_page_tone(cur)
            self._set_page_head(self._items.get(cur))
            # صفوف الإجمالي والدرجات تُلوَّن بالشيفرة لحظة العرض
            self._forget_reads()
            self._refresh_current()
        except Exception as e:                       # noqa: BLE001
            err(self, e)
        self._sync_art()

    # ══ 5.12.110: «نوع الفواتير المعتمد» ══
    def _sync_doc_layout(self):
        from ui import doc_layout
        cur = doc_layout.current()
        for k, a in getattr(self, "_inv_acts", {}).items():
            a.setChecked(k == cur)

    def _set_doc_layout(self, kind):
        """كل الشاشات على النوع المختار — والمفتوح منها يتحوّل في الحال."""
        from ui import doc_layout
        try:
            doc_layout.set_all(kind, self.user.get("username", ""))
        except Exception as e:                       # noqa: BLE001
            err(self, e)
        self._sync_doc_layout()

    def _sync_bulk_mode(self):
        try:
            from models import stock_home
            with db(readonly=True) as conn:
                cur = stock_home.bulk_mode(conn)
        except Exception:                            # noqa: BLE001
            cur = "split"
        for k, a in getattr(self, "_bulk_acts", {}).items():
            a.setChecked(k == cur)

    def _set_bulk_mode(self, mode):
        """«فصل» أو «عام» للرقمين التجميعيين — والسنة كلها تتبعه (بقيود
        مستنداتها نفسها)، فيصحّ بعده تعديل أي مستندٍ قديم وحذفه."""
        from models import italian
        try:
            with busy(self):
                with db() as conn:
                    italian.set_mode(conn, mode,
                                     self.user.get("username", ""))
        except Exception as e:                       # noqa: BLE001
            err(self, e)
        self._sync_bulk_mode()
        try:
            self._refresh_current()
        except Exception:                            # noqa: BLE001
            pass

    # ══ 5.12.111: رمز QR للصور في القالب — يظهر أو يُخفى ══
    def _sync_print_qr(self):
        try:
            from services import invoice_share
            with db(readonly=True) as conn:
                on = invoice_share.print_qr(conn)
        except Exception:                            # noqa: BLE001
            on = False
        a = getattr(self, "_a_pqr", None)
        if a is not None:
            a.blockSignals(True)
            a.setChecked(on)
            a.blockSignals(False)

    def _set_print_qr(self, on):
        try:
            from services import invoice_share
            with db() as conn:
                invoice_share.set_print_qr(conn, bool(on),
                                           self.user.get("username", ""))
        except Exception as e:                       # noqa: BLE001
            err(self, e)
        self._sync_print_qr()

    def _qr_mode(self):
        try:
            from services import invoice_share
            with db(readonly=True) as conn:
                return invoice_share.mode(conn)
        except Exception:
            return "auto"

    def _set_qr_mode(self, value):
        try:
            from services import invoice_share
            with db() as conn:
                invoice_share.set_mode(conn, value,
                                       self.user.get("username"))
            if value == "cloud":
                info(self, "رمز الفاتورة سيحمل رابطاً سحابياً يفتحه "
                           "العميل من أي مكان.\n\n"
                           "يتطلب مجلد تخزين عام باسم «invoice-photos» "
                           "في حسابك السحابي. وإن تعذّر الرفع "
                           "فلن يُطبع رمز — اختر «تلقائي» ليعود للرابط "
                           "المحلي عند التعذّر.")
            elif value == "lan":
                info(self, "رمز الفاتورة سيحمل رابطاً على الشبكة المحلية "
                           "وحدها.\n\nيفتحه من كان جواله على الشبكة "
                           "المحلية والنظام يعمل — ولا يفتحه العميل بعد "
                           "خروجه.")
        except Exception as e:
            err(self, e)

    def _qr_diagnose(self):
        """يمشي مسار رمز QR خطوةً خطوة ويعرض أين توقّف بالضبط.

        الطباعة لا تتوقف لأجل صورة، فكل تعذّر فيها صامت — وهذا يحمي
        المستند لكنه يُعمي المستخدم عن السبب. هذه النافذة تكشفه.
        """
        try:
            from services import invoice_share
            # تسعُ خطواتٍ منها نداءاتُ شبكةٍ برفعٍ وقراءةٍ وجلبٍ
            # للرابط — دقيقةٌ كاملة على اتصالٍ بطيء. على خيط الواجهة
            # كانت النافذة تبقى سوداء طوالها.
            def _report():
                with db() as conn:
                    return invoice_share.report(conn)

            ok, txt, ex = run_bg(_report, parent=self,
                                 text="جارٍ فحص مسار الرمز…",
                                 stage="فحص QR", timeout=90.0)
            if ex:
                raise ex
            if not ok:
                warn(self, "تأخّر الفحص أكثر من دقيقة ونصف — الاتصال "
                           "بالإنترنت بطيءٌ أو محجوب. أعد المحاولة، أو "
                           "استعمل «رمز على الشبكة المحلية».")
                return
            box = QtWidgets.QMessageBox(self)
            box.setWindowTitle("فحص رمز QR على الفاتورة")
            box.setIcon(QtWidgets.QMessageBox.Information)
            box.setText("نتيجة فحص مسار الرمز لآخر فاتورة:")
            box.setDetailedText(txt)
            box.setInformativeText(
                txt if len(txt) < 900 else
                "التفاصيل كاملةً في «إظهار التفاصيل».")
            b_sql = box.addButton("📋 نسخ أمر SQL لصلاحيات المجلد",
                                  QtWidgets.QMessageBox.ActionRole)
            b_pub = box.addButton("☁ نشر الفواتير المفعَّلة غير المنشورة",
                                  QtWidgets.QMessageBox.ActionRole)
            box.addButton("إغلاق", QtWidgets.QMessageBox.RejectRole)
            box.exec_()
            if box.clickedButton() is b_sql:
                QtWidgets.QApplication.clipboard().setText(
                    invoice_share.policy_sql())
                info(self,
                     "نُسخ الأمر. الصقه في Supabase ← SQL Editor ثم "
                     "Run.\n\n"
                     "• يحذف أي سياسة سابقة بنفس الاسم أولاً، فلا يفشل "
                     "بـ«already exists» — وهذا الخطأ يُفشل الدفعة كلها "
                     "فيبقى ما بعده غير منفَّذ.\n"
                     "• يمنح القراءة والرفع والاستبدال معاً.\n\n"
                     "ثم أعد هذا الفحص: سطر الرفع يجب أن يصير ✔.")
            elif box.clickedButton() is b_pub:
                self._qr_republish()
        except Exception as e:
            err(self, e)

    def _qr_republish(self):
        """يمنح روابط سحابية للفواتير التي طُبعت برابطٍ محلي.

        بعد إصلاح صلاحيات المجلد تبقى الفواتير السابقة بلا رابط عام،
        فرموزها المطبوعة لا تُفتح إلا من شبكة المصنع. هذا يعالجها
        دفعةً واحدة — بلا إعادة ترحيل، والرمز المطبوع لا يتغيّر.
        """
        try:
            import config
            from services import invoice_share
            # نشرٌ دفعي: فاتورةٌ بعد فاتورة عبر الإنترنت. مئةُ فاتورةٍ
            # تعني دقائق — لا يجوز أن تمرّ على خيط الواجهة.
            _co = config.COMPANY_NAME
            ok, out, ex = run_bg(
                lambda: invoice_share.republish_pending(_co),
                parent=self, text="جارٍ نشر الفواتير…", stage="نشر دفعي",
                timeout=600.0)
            if ex:
                raise ex
            if not ok:
                warn(self, "ما زال النشر جارياً في الخلفية — أعد فتح "
                           "«لماذا لم يظهر الرمز؟» بعد قليل لمعرفة ما تمّ.")
                return
            done, total = out
            if not total:
                info(self, "لا توجد فواتير مفعَّلة تنتظر النشر.")
            elif done:
                info(self, f"نُشرت {done:,} فاتورة من {total:,}."
                           + ("" if done == total else
                              "\n\nتوقّف الباقي — أعد الفحص لمعرفة السبب."))
            else:
                err(self, "لم تُنشر أي فاتورة — الرفع ما زال مرفوضاً.\n\n"
                          "نفّذ أمر SQL لصلاحيات المجلد أولاً "
                          "(زر «نسخ أمر SQL» في شاشة الفحص).")
        except Exception as e:
            err(self, e)

    def _qr_usage(self):
        """يعرض ما تشغله صفحات الفواتير وصورها من المساحة السحابية."""
        try:
            from services import invoice_share
            with db(readonly=True) as conn:
                u = invoice_share.usage(conn)
            txt = (
                f"صور الموديلات المرفوعة: {u['images']:,} صورة — "
                f"{_nf.f2(u['image_mb'])} ميجابايت\n"
                f"صفحات الفواتير المنشورة: {u['pages']:,} صفحة — "
                f"{_nf.f2(u['page_mb'])} ميجابايت\n"
                f"الإجمالي: {_nf.f2(u['total_mb'])} ميجابايت\n\n"
                "الصورة تُصغَّر وتُضغط قبل رفعها، وتُرفع **مرة واحدة** "
                "مهما تكرّر موديلها في الفواتير — فلا تتضاعف المساحة "
                "مع كل فاتورة.")
            orph, omb = u.get("orphans", 0), u.get("orphan_mb", 0.0)
            if not orph:
                info(self, txt, "المساحة السحابية")
                return
            if ask(self,
                   txt + f"\n\n♻ صورٌ لم تعد تستعملها أي فاتورة منشورة: "
                         f"{orph:,} صورة — {_nf.f2(omb)} ميجابايت.\n\n"
                         "حذفها الآن؟ (مساحة محجوزة بلا مقابل — ولا يُحذف "
                         "رقمٌ محاسبي ولا صفحةٌ ما زالت مستعملة)",
                   "المساحة السحابية"):
                with busy(self, "جارٍ حذف الصور غير المستعملة…",
                          stage="تنظيف التخزين"):
                    with db() as conn:
                        n, mb = invoice_share.purge_orphan_images(
                            conn, self.user.get("username"))
                info(self, f"حُذفت {n:,} صورة — استُرجع "
                           f"{_nf.f2(mb)} ميجابايت.")
        except Exception as e:
            err(self, e)

    def _qr_purge(self):
        """يحذف صفحات الفواتير الأقدم من سنة — وصور الموديلات تبقى."""
        try:
            import datetime as _dt
            from services import invoice_share
            cut = (_dt.date.today() - _dt.timedelta(days=365)).isoformat()
            if not ask(self,
                       f"حذف صفحات الفواتير الأقدم من {cut} من التخزين "
                       "السحابي؟\n\n"
                       "• لا يُحذف رقمٌ محاسبي ولا فاتورة — الصفحة "
                       "المعروضة على الجوال وحدها.\n"
                       "• صور الموديلات تبقى: الصورة الواحدة تشير "
                       "إليها فواتير كثيرة.\n"
                       "• رموز QR على الأوراق القديمة لن تفتح بعدها."):
                return
            with db() as conn:
                n = invoice_share.purge_pages(
                    conn, cut, self.user.get("username"))
            info(self, f"حُذفت {n:,} صفحة فاتورة من التخزين السحابي.")
        except Exception as e:
            err(self, e)

    # ══════════ لون العملية في شريط الشاشة (5.2.2) ══════════
    def set_page_tone(self, tone=None, label=""):
        """شريط عنوان الشاشة بلون العملية: أخضر للبيع والقبض، أحمر للمرتجع
        والصرف — وشارةٌ بجانب العنوان باسمها. وبلا عملية: كما كان."""
        from ui.widgets import op_tone
        sb = getattr(self, "_subbar", None)
        badge = getattr(self, "tone_badge", None)
        if sb is None or badge is None:
            return
        c = op_tone.colors(tone) if tone else None
        try:
            from ui.widgets import art_strip
            art = art_strip.art_on()
            if art:
                # 5.12.146: السطح نفسه في كل الشاشات، بلون العملية الفاتح
                from ui.widgets.title_plaque import bar_css
                css = bar_css(theme.palette(theme.current_theme()), c)
                if sb.styleSheet() != css:
                    sb.setStyleSheet(css)
            if c is None:
                if not art:
                    sb.setStyleSheet("")
                self.crumb.setStyleSheet("")
                badge.setVisible(False)
                return
            fg, bg, edge = c
            self.crumb.setStyleSheet(f"color: {fg};")
            if not art:
                sb.setStyleSheet(f"QFrame#subbar {{ background: {bg};"
                                 f" border-bottom: 3px solid {edge}; }}")
                badge.show_plain(tone, label, edge)
                badge.setVisible(bool(label))
                return
            badge.show_tone(tone, label)
            badge.setVisible(bool(label))
        except RuntimeError:
            pass

    def _apply_page_tone(self, screen):
        """لون الشاشة الظاهرة — من `page_tone()` إن كانت لها عملية."""
        real = None
        if screen is not None and not (isinstance(screen, Lazy)
                                       and not screen.built):
            real = getattr(screen, "real", screen)
        tone, label = None, ""
        try:
            fn = getattr(real, "_apply_tone", None)
            if callable(fn):
                fn(notify=False)          # خانة العملية بلون المظهر الحالي
            fn = getattr(real, "page_tone", None)
            if callable(fn):
                tone, label = fn()
        except Exception:
            tone, label = None, ""
        self.set_page_tone(tone, label)

    def refresh_page_tone(self, widget):
        """تُناديها الشاشة حين تتغيّر عمليتها — وتُطبَّق إن كانت هي الظاهرة."""
        try:
            cur = self.screens[getattr(self, "_current_row", 0)]
            real = getattr(cur, "real", cur) if not (
                isinstance(cur, Lazy) and not cur.built) else None
        except Exception:
            return
        if real is widget:
            self._apply_page_tone(cur)

    def _set_theme(self, name):
        try:
            theme.set_theme(name, self.user.get("username"))
            theme.apply(QtWidgets.QApplication.instance(), theme=name)
            self._dress()                # وشاشة الدخول القادمة تتبعه
            self._apply_nav_icons()
            try:
                self._apply_page_tone(self.screens[self._current_row])
            except Exception:
                pass
            self._set_page_head(self._items.get(
                self.screens[getattr(self, "_current_row", 0)]))
            # ألوانٌ تُرسم بالشيفرة (صفّ الإجمالي، الدرجات) تُقرأ من
            # المظهر لحظة العرض — فتُعاد قراءة الشاشة لتأخذ ألوانه
            self._forget_reads()
            self._refresh_current()
        except Exception as e:
            err(self, e)

    def _set_scale(self, value):
        try:
            theme.set_scale(value, self.user.get("username"))
            theme.apply(QtWidgets.QApplication.instance(), scale=value)
        except Exception as e:
            err(self, e)

    def _set_font(self, key):
        try:
            from ui import fonts as _fonts
            _fonts.set_choice(key, self.user.get("username"))
            theme.apply(QtWidgets.QApplication.instance())
            self.toast("✔ طُبّق الخط: " + dict(_fonts.CHOICES).get(key, key))
        except Exception as e:
            err(self, e)

    def _set_fluent(self, on):
        from ui import kit as _kit
        if not _kit.set_preferred(bool(on)):
            err(self, "تعذّر حفظ الاختيار في مجلد البيانات")
            return
        if bool(on) and not _kit.ACTIVE and "غير مثبّتة" in _kit.REASON:
            info(self, "حُفظ الاختيار، لكن مكتبة QFluentWidgets غير موجودة "
                       "في هذه النسخة.\n\nتُضاف ببناء EXE جديد (MAKE_EXE.bat) "
                       "أو بتثبيتها: pip install -r requirements.txt",
                 "الواجهة الحديثة")
            return
        info(self, ("تُفتح الواجهة الحديثة" if on else "تُفتح الواجهة الكلاسيكية")
             + " عند تشغيل البرنامج في المرة القادمة.", "الواجهة الحديثة")

    def _set_effects(self, on):
        try:
            from ui.widgets import effects as _fx
            _fx.set_enabled(bool(on), self.user.get("username"))
            _fx.refresh_all()
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  أدواتٌ حديثة موحّدة: بحث الجدول · تحديث · تصدير · اختصارات
    # ══════════════════════════════════════════════════════════════

    def toast(self, text, ms=2200):
        try:
            from ui.widgets import toast as _t
            return _t.show(self, text, ms)
        except Exception:
            return None

    def _current_page(self):
        try:
            return self.stack.currentWidget()
        except Exception:
            return None

    def _table_target(self):
        from ui.widgets import table_search as ts
        v = ts.target_view()
        if v is None or not v.isVisible() or v.objectName() == "sidebar":
            v = ts.largest_visible(self._current_page())
        return v

    def search_table(self):
        """Ctrl+F: شريط بحثٍ فوريّ فوق الجدول المعروض."""
        from ui.widgets import table_search as ts
        v = self._table_target()
        if v is None:
            self.toast("لا جدول في هذه الشاشة يُبحث فيه")
            return None
        return ts.open_search(v)

    def refresh_screen(self):
        """F5: يعيد قراءة الشاشة الظاهرة من القاعدة."""
        row = getattr(self, "_current_row", 0)
        scr = self.screens[row] if 0 <= row < len(self.screens) else None
        if scr is None or not callable(getattr(scr, "refresh", None)):
            return
        self._refresh_current()
        self.toast("↻ حُدّثت الشاشة")

    def export_table(self):
        """Ctrl+Shift+E: يصدّر الجدول المعروض إلى Excel."""
        v = self._table_target()
        name = self.crumb.text() if hasattr(self, "crumb") else "جدول"
        if hasattr(v, "rows_matrix") and hasattr(v, "export_csv"):
            v.export_csv(self, name)          # جدول النموذج (4.69)
            return
        if not isinstance(v, QtWidgets.QTableWidget):
            self.toast("لا جدول في هذه الشاشة يُصدَّر")
            return
        try:
            from ui.widgets.table_tools import export_csv
            export_csv(self, v, name)
        except Exception as e:
            err(self, e)

    SHORTCUTS = (
        ("Ctrl+K", "بحثٌ موحّد: أي شاشة أو حساب أو جهة"),
        ("Ctrl+F", "بحثٌ فوريّ داخل الجدول المعروض (Esc يغلقه)"),
        ("F5", "تحديث الشاشة الحالية من القاعدة"),
        ("Ctrl+Shift+E", "تصدير الجدول المعروض إلى Excel"),
        ("Enter / الأسهم", "الانتقال بين خانات الإدخال للأمام وللخلف"),
        ("120+35.5 ثم Enter", "حاسبةٌ في كل خانة وزنٍ أو مبلغ"),
        ("١٢٫٥", "الأرقام العربية تُقبل في الخانات وتتحوّل إلى 12.5"),
        ("F1", "هذه القائمة"),
    )

    def show_shortcuts(self):
        """F1: نافذةٌ بكل الاختصارات والخصائص الحديثة."""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("الاختصارات والخصائص")
        dlg.setMinimumWidth(560)
        t = kit.TableWidget(len(self.SHORTCUTS), 2)
        t.setHorizontalHeaderLabels(["الاختصار", "ما يفعله"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        for i, (k, d) in enumerate(self.SHORTCUTS):
            a = QtWidgets.QTableWidgetItem(k)
            a.setTextAlignment(QtCore.Qt.AlignCenter)
            f = a.font()
            f.setBold(True)
            a.setFont(f)
            t.setItem(i, 0, a)
            t.setItem(i, 1, QtWidgets.QTableWidgetItem(d))
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        t.verticalHeader().setDefaultSectionSize(40)
        t.setMinimumHeight(40 * len(self.SHORTCUTS) + 50)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        box.button(QtWidgets.QDialogButtonBox.Close).setText("إغلاق")
        box.rejected.connect(dlg.reject)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(t)
        lay.addWidget(box)
        self._shortcuts_dlg = dlg
        dlg.exec_()

    # ══════════ شريط الحالة ══════════
    _DAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة",
             "السبت", "الأحد")

    def _build_status_bar(self):
        """شريطٌ سفليّ هادئ: المستخدم · المصنع · الإصدار · الوقت · الاختصارات."""
        try:
            sb = self.statusBar()
            sb.setObjectName("statusbar")
            sb.setSizeGripEnabled(False)
            u = self.user.get("full_name") or self.user.get("username", "")
            try:
                fac = self._factory_name()
            except Exception:
                fac = getattr(config, "COMPANY_NAME", "")
            # 5.12.87: شريطٌ واحد يقيس عرضه — كل بندٍ كاملٌ أو مختصر، لا
            # بنودٌ مضغوطة فوق بعضها ولا نصٌّ مقصوص (`ui.widgets.status_strip`)
            strip = self._strip = StatusStrip()

            def item(name, forms, link=None, tip="", end=False, kind=None):
                if link is None:
                    w = QtWidgets.QLabel("")
                    w.setObjectName(kind or "statusItem")
                    w.setAlignment(QtCore.Qt.AlignCenter)
                else:
                    w = kit.PushButton("")
                    w.setObjectName("statusLink")
                    w.setFlat(True)
                    w.setCursor(QtCore.Qt.PointingHandCursor)
                    w.clicked.connect(link)
                w.setToolTip(tip)
                strip.add(name, w, end=end)
                set_forms(w, forms)
                return w

            ver = getattr(config, "APP_VERSION", "")
            self._sb_user = item("user", [f"👤 {u}"], tip=f"المستخدم: {u}")
            self._sb_fac = item("factory", [f"🏢 {fac}"] if fac else None,
                                tip=fac)
            # 5.12.99: لا بند للرابط — لون اسم الحساب حاله، وثلاث نقرات عليه
            # تفتح «فحص · تفعيل» (`ui.link_quick_dialog`)
            from ui.link_quick_dialog import TripleClick
            for w in (self._sb_user, self._sb_fac):
                if w is not None:
                    TripleClick(w, self._open_link_quick)
            # 5.12.134: يظهر وحده إن وُجد تلفٌ في ملف البيانات — بلا نافذة
            self._sb_data = item("data", None, link=self._why_data)
            # نسخة الفلاشة: نسخٌ واستعادة — والنقر يفتحها (5.12.37)
            self._sb_usb = item("usb", ["🛡 …"], link=self.open_usb_mirror)
            # الربط مع الهيئة — والنقر يفتحه
            self._sb_zatca = item("zatca", ["🧾 …"], link=self.open_fatoora)
            QtCore.QTimer.singleShot(400, self._tick_fatoora)
            # 5.12.86: يتبع الواقع — رفضٌ أو شهادةٌ تنتهي يظهران وحدهما
            self._zatca_timer = QtCore.QTimer(self)
            self._zatca_timer.timeout.connect(self._tick_fatoora)
            self._zatca_timer.start(60_000)
            # 5.12.82: المراجع الآلي — يراجع الحسابات بنفسه بعد كل تغيير
            try:
                from ui.self_audit_ui import SelfAuditBadge, SelfAuditWatcher
                self.self_audit = SelfAuditWatcher(self)
                self._sb_audit = SelfAuditBadge(self.self_audit)
                strip.add("audit", self._sb_audit)
            except Exception:
                pass
            # 5.12.99: «⬆ تحديث جديد X» هنا — لا شريط أعلى البرنامج
            strip.add("update", self.update_banner)
            set_forms(self.update_banner, None)
            self._sb_hint = item(
                "hint", ["Ctrl+K بحث · F5 تحديث · F1 الاختصارات"], end=True,
                kind="statusHint",
                tip="Ctrl+K بحث · Ctrl+F بحث في الجدول · F5 تحديث · "
                    "F1 الاختصارات")
            self._sb_ver = item("version", [f"الإصدار {ver}", ver], end=True,
                                tip=f"إصدار البرنامج {ver}")
            self._sb_clock = item("clock", ["🕒"], end=True)
            # عند الضيق: من الأقل أهمية إلى الأهم
            strip.set_steps([
                ("hint", "hide"), ("version", 1), ("audit", 1), ("zatca", 1),
                ("clock", 1), ("update", 1), ("usb", 1), ("version", "hide"),
                ("audit", 2), ("zatca", 2), ("update", 2), ("clock", 2),
                ("usb", 2)])
            sb.addWidget(strip, 1)
            try:
                from services import usb_mirror as _um
                _um.start_worker()
            except Exception:
                pass
            self._usb_timer = QtCore.QTimer(self)
            self._usb_timer.timeout.connect(self._tick_usb)
            self._usb_timer.start(2_000)
            QtCore.QTimer.singleShot(800, self._tick_usb)
            self._link_timer = QtCore.QTimer(self)
            self._link_timer.timeout.connect(self._tick_link)
            self._link_timer.start(5_000)      # الحارس يفحص كل 5 ثوانٍ
            QtCore.QTimer.singleShot(1500, self._tick_link)
            # مُرسِل الفواتير الإلكترونية في الخلفية — لا يفعل شيئاً ما لم
            # يُفعَّل الربط، ويُرسل المعلّق فور عودة الإنترنت
            try:
                from services.fatoora import ledger as _ft
                _ft.start_worker()
            except Exception:
                pass
            self._tick_clock()
            self._clock = QtCore.QTimer(self)
            self._clock.timeout.connect(self._tick_clock)
            self._clock.start(20_000)
            # بُني بعد `switch(0)`: يأخذ حالة الشاشة الحالية
            sb.setVisible(getattr(self, "_current_row", 0) == 0)
        except Exception:
            pass

    def _tick_clock(self):
        try:
            now = QtCore.QDateTime.currentDateTime()
            day = self._DAYS[now.date().dayOfWeek() - 1]
            hm = now.toString("hh:mm")
            full = f"🕒 {day} {now.toString('dd-MM-yyyy')} · {hm}"
            set_forms(self._sb_clock, [
                full, f"🕒 {now.toString('dd-MM')} · {hm}", hm])
            self._sb_clock.setToolTip(full[2:])
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════════
    #  شريط الأوامر الموحّد (Ctrl+K)
    # ══════════════════════════════════════════════════════════════

    def _palette_static(self):
        """ما يُبحث فيه بلا استعلام: الشاشات والأسماء المفهرسة سلفاً."""
        from ui.widgets import palette as pal
        items = []
        for idx, name in sorted(getattr(self, "_screen_keys", {}).items()):
            if not self._plan_allows(idx):
                continue
            node = self._items.get(self.screens[idx]) \
                if 0 <= idx < len(self.screens) else None
            shown = node.text(0) if node is not None else name
            hint = "" if shown == name else name
            items.append((pal.SCREEN, shown, hint, idx))
        try:
            for i in range(self.quick.count()):
                items.append((pal.ACCOUNT, self.quick.itemText(i), "",
                              self.quick.itemData(i)))
        except Exception:
            pass
        return items

    def open_palette(self):
        """يفتح نافذة البحث الموحّد — من أي شاشة وأي حقل."""
        try:
            from database.database import db as _db
            from ui.widgets import palette as pal

            def lookup(text):
                with _db(readonly=True) as conn:
                    return pal.db_lookup(conn, text)

            dlg = pal.CommandPalette(self, self._palette_static(),
                                     self._palette_pick, lookup)
            dlg.exec_()
        except Exception as e:
            err(self, e)

    def _palette_pick(self, kind, payload):
        """ينفّذ ما اختاره المستخدم من شريط الأوامر."""
        from ui.widgets import palette as pal
        try:
            if kind == pal.SCREEN:
                self.switch(int(payload))
            elif kind == pal.ACCOUNT:
                self.open_ledger(payload)
            elif kind == pal.WORK_ORDER:
                self._open_named("حركة الطقم", "open_for_wo", payload)
            elif kind == pal.INVOICE:
                self._open_named("أرشيف المستندات والطباعة",
                                 "open_for_term", payload)
        except Exception as e:
            err(self, e)

    def goto_by_name(self, name):
        """ينتقل إلى شاشة باسمها الافتراضي — للوصلات داخل الشاشات.

        يُطابَق بالاسم الافتراضي لا بالفهرس: الفهرس يتغيّر مع كل
        إضافة شاشة، وقد أفسد ترتيب القائمة مرةً من قبل.
        """
        idx = self._index_of(name)
        if idx is not None:
            self.switch(idx)
        return idx is not None

    def _index_of(self, name):
        keys = getattr(self, "_screen_keys", {})
        for idx, key in keys.items():
            if key == name:
                return idx
        for idx, key in keys.items():
            if name in key or key in name:
                return idx
        return None

    def _open_named(self, name, method, arg):
        """يفتح شاشةً باسمها ثم يستدعي دالتها بالوسيط بعد اكتمال بنائها."""
        if not self.goto_by_name(name):
            err(self, f"الشاشة «{name}» غير متاحة لهذا المستخدم")
            return

        def _run():
            try:
                idx = self._index_of(name)
                scr = self.screens[idx]
                real = getattr(scr, "real", scr)
                fn = getattr(real, method, None)
                if callable(fn):
                    fn(arg)
            except Exception as e:
                err(self, e)

        QtCore.QTimer.singleShot(0, _run)

    # ══════════════════════════════════════════════════════════════
    #  البحث السريع
    # ══════════════════════════════════════════════════════════════

    def _load_quick_index(self):
        """يبني فهرس البحث السريع: الجهات أولاً ثم بقية الحسابات.

        الجهات أولاً لأنها المقصودة في تسعة من كل عشرة أسئلة، وبقية
        الحسابات بعدها فلا يضطر أحد لفتح شجرة الحسابات ليقرأ كشفاً.
        """
        try:
            from models.accounts import list_postable
            sig = self._quick_sign()
            with db(readonly=True) as conn:
                ents = conn.execute(
                    "SELECT e.name, a.code FROM entities e"
                    " JOIN accounts a ON a.id=e.account_id"
                    " WHERE e.is_deleted=0 ORDER BY e.name").fetchall()
                accs = list_postable(conn)
            seen = set()
            self.quick.blockSignals(True)
            self.quick.clear()
            for e in ents:
                if e["code"] in seen:
                    continue
                seen.add(e["code"])
                self.quick.addItem(e["name"], e["code"])
            for a in accs:
                if a["code"] in seen:
                    continue
                self.quick.addItem(f"{a['code']} — {a['name']}", a["code"])
            self.quick.setCurrentIndex(-1)
            if self.quick.lineEdit():
                self.quick.lineEdit().clear()
            self.quick.blockSignals(False)
            self._quick_sig = sig
        except Exception:
            pass          # البحث السريع رفاهية لا تُعطّل الإقلاع

    def _quick_open(self, *_):
        """يفتح كشف حساب الاسم المختار في دفتر الأستاذ.

        5.8.5: «Enter» بعد كتابة الاسم كان يصل قبل أن تُفهم الكتابة —
        فيفتح الحساب المختار قبله أو لا شيء. الآن يُفهم المكتوب أولاً
        (`_resolve`)، ويُفتح كل اختيارٍ مرةً واحدة."""
        import time
        try:
            q = self.quick
            txt = q.lineEdit().text().strip() if q.lineEdit() else ""
            if txt and (q.currentIndex() < 0
                        or q.itemText(q.currentIndex()) != txt):
                q._resolve()
            code = q.currentData()
            if code is None:
                if txt:
                    from ui.widgets.common import info
                    info(self, f"لا حساب ولا جهة باسم «{txt}» — اكتب أول "
                               "الحروف واختر من القائمة")
                return
            last = self.__dict__.get("_quick_last")
            now = time.monotonic()
            if last and last[0] == code and now - last[1] < 0.8:
                return                     # النداء نفسه من إشارةٍ ثانية
            self._quick_last = (code, now)
            self.open_ledger(code)
        except Exception as e:
            err(self, e)

    def open_ledger_by_account(self, account_id):
        """Drill-down من شاشة أرصدة الأستاذ المساعد إلى دفتر أستاذ الجهة."""
        if not self.gl_screen:
            return
        with db() as conn:
            row = conn.execute("SELECT code FROM accounts WHERE id=?",
                               (account_id,)).fetchone()
        if row:
            self.open_ledger(row["code"])

    def open_ledger(self, account_code):
        """Drill-down: يُستدعى من بطاقات لوحة التحكم — يفتح دفتر الأستاذ
        العام مفلتراً جاهزاً على حساب البطاقة المضغوطة."""
        if not self.gl_screen:
            return
        self._goto(self.gl_screen)
        # الشاشة تُبنى عند الانتقال إليها، فيُؤجَّل الفتح لدورة أحداث
        # لاحقة حتى تكتمل — وإلا ضاع الحساب وظهرت «اختر الحساب».
        QtCore.QTimer.singleShot(
            0, lambda: self._open_code_now(account_code))

    def _open_code_now(self, account_code):
        """يفتح الحساب في دفتر الأستاذ بعد اكتمال بنائه."""
        try:
            scr = self.gl_screen
            real = getattr(scr, "real", scr)
            fn = getattr(real, "open_for_code", None)
            if callable(fn):
                fn(account_code)
        except Exception:
            pass

    def open_entry_in_ledger(self, entry_id):
        """يُستدعى من أداة المطابقة: يفتح دفتر الأستاذ على أول حساب
        يمسّه القيد المختل لمعالجته مباشرة."""
        if not self.gl_screen:
            return
        with db() as conn:
            row = conn.execute(
                "SELECT a.code FROM journal_lines l"
                " JOIN accounts a ON a.id=l.account_id"
                " WHERE l.entry_id=? ORDER BY l.id LIMIT 1",
                (entry_id,)).fetchone()
        if row:
            self.open_ledger(row["code"])

    def open_usb_mirror(self):
        """«🛡 نسخة الفلاشة التلقائية» — اختيار الفلاشة ومتابعتها."""
        from ui import usb_mirror_dialog
        try:
            fac = self._factory_name()
        except Exception:
            fac = ""
        usb_mirror_dialog.open_dialog(self, factory=fac)
        self._tick_usb()

    def open_usb_restore(self):
        """«♻ استعادة من فلاشة» (5.12.87) — من داخل النظام."""
        try:
            from ui import usb_restore_dialog
            usb_restore_dialog.open_dialog(self)
        except Exception as e:
            err(self, e)

    def _why_data(self):
        info(self, "وُجد تلفٌ في ملف البيانات على القرص.\n\nأغلق البرنامج"
                   " وافتحه: يُصلح نفسه عند الفتح قبل أي عمل. ولا يُحذف شيء —"
                   " الملف القديم يُحفظ جانباً.")

    def _tick_data(self):
        w = getattr(self, "_sb_data", None)
        if w is None:
            return
        try:
            from services import storage
            bad = bool(storage.damaged())
        except Exception:
            return
        if bad != bool(getattr(self, "_data_bad", False)):
            self._data_bad = bad
            set_forms(w, ["⚠ ملف البيانات فيه تلف — أغلق البرنامج وافتحه"
                          " ليُصلح", "⚠ أغلق البرنامج وافتحه"] if bad else None)
            w.setStyleSheet("color:#9A1414;")    # بعد ظهوره: قبله لا يُعتمد

    def _tick_usb(self):
        self._tick_data()
        b = getattr(self, "_sb_usb", None)
        if b is None:
            return
        try:
            from services import usb_mirror
            from ui.usb_mirror_dialog import COLORS
            text, kind = usb_mirror.describe()
            forms = [text] + usb_mirror.short_forms(kind)
        except Exception:
            return
        set_forms(b, forms)
        tip = {"ok": "نسخة الفلاشة محدَّثة — تُستعاد على أي جهاز",
               "off": "اضغط لاختيار فلاشة تُحفظ عليها نسخة حيّة من "
                      "البرنامج والبيانات، أو للاستعادة من فلاشة"}.get(
                          kind, "اضغط للتفاصيل")
        b.setToolTip(f"{text}\n{tip}")
        css = f"color: {COLORS.get(kind, '#333')};"
        if b.styleSheet() != css:
            b.setStyleSheet(css)

    def do_backup(self):
        try:
            backup.backup_now()
            from services import storage
            n = len(storage.list_backups())
            info(self, f"تم إنشاء نسخة احتياطية على هذا الجهاز.\n\n"
                       f"المحفوظ: {n} من آخر {storage.KEEP_LAST} نسخة — "
                       f"وتسترجع أيّها من سهم زر «💾 نسخة».")
        except Exception as e:
            err(self, e)

    def open_backups(self):
        try:
            from ui.backups_dialog import open_dialog
            open_dialog(self, self.user)
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  إيقاف البرنامج من الإدارة — الشيء الوحيد الذي يأتي من السحابة
    # ══════════════════════════════════════════════════════════════

    def _start_account_guard(self):
        """يسأل دورياً: هل ما زال الحساب نشطاً؟ — لحسابات المصانع."""
        if self.is_super or not self.user.get("username"):
            return
        try:
            from services import licensing
            self._guard = licensing.AccountGuard(
                self.user["username"],
                lambda: QtCore.QMetaObject.invokeMethod(
                    self, "_on_suspended", QtCore.Qt.QueuedConnection))
            self._guard.start()
        except Exception:
            self._guard = None

    @QtCore.pyqtSlot()
    def _on_suspended(self):
        """أوقفت الإدارة الحساب: يُحفظ كل شيء ثم يُغلق البرنامج."""
        try:
            from services import storage
            storage.make_backup("exit")
        except Exception:
            pass
        why = ("انتهى الاشتراك" if getattr(getattr(self, "_guard", None),
                                           "reason", "") == "expired"
               else "أوقفت الإدارة هذا الحساب")
        QtWidgets.QMessageBox.critical(
            self, "تم إيقاف البرنامج",
            f"{why} — سيُغلق البرنامج الآن.\n\n"
            "بياناتك محفوظة على هذا الجهاز كما هي ولم يُحذف منها شيء.\n"
            "للتفعيل يرجى مراجعة الإدارة.")
        self._suspended = True
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.quit()

    def _warn_guard_off(self):
        """حماية المخزون (الذهب المشغول · ايطالي/نواعم · حركة الأطقم) ليست
        في وضعها الكامل — يُنبَّه المستخدم ليعيدها بعد ما يصحّحه."""
        try:
            from models import stock_guard
            if stock_guard.mode() == "on":
                return
            info(self, "⚠ حماية المخزون موقوفةٌ مؤقتاً في هذا الإصدار.\n\n"
                       "تستطيع الآن تعديل القيود اليومية القديمة على الذهب "
                       "المشغول وتصحيحها — وكل تغيّرٍ يُسجَّل في سجل التتبع."
                       "\n\nبعد أن تنتهي من التصحيح ثبّت التحديث التالي فوراً"
                       " لتعود الحماية كاملة.")
        except Exception:
            pass

    def _warm_photos(self):
        try:
            from services import models_web
            models_web.warm_async()
        except Exception:
            pass

    def _start_models_link(self):
        # 5.8.5: حارس الرابط يبدأ من الإقلاع (قبل الدخول) — وهنا احتياطاً
        # إن لم يبدأ؛ وهو يعيد الرابط ويبقي الجهاز مستيقظاً ويراقبه
        try:
            from services import link_keeper
            link_keeper.start()
        except Exception:
            try:
                import threading
                from services import models_web
                threading.Thread(target=models_web.autostart, daemon=True,
                                 name="models-link").start()
            except Exception:
                pass

    # ══════════ 5.8.5: البرنامج في الخلفية ما دام رابط المدير يعمل ══════════
    def _keep_in_background(self):
        try:
            from services import link_keeper
            return (QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()
                    and link_keeper.active())
        except Exception:
            return False

    def _ensure_tray(self):
        tray = self.__dict__.get("_tray")
        if tray is not None:
            return tray
        icon = self.windowIcon()
        if icon.isNull():
            icon = QtWidgets.QApplication.instance().windowIcon()
        tray = QtWidgets.QSystemTrayIcon(icon, self)
        tray.setToolTip("التطبيق يعمل في الخلفية")
        menu = QtWidgets.QMenu(self)
        menu.setLayoutDirection(QtCore.Qt.RightToLeft)
        menu.addAction("فتح البرنامج", self._show_from_tray)
        menu.addSeparator()
        menu.addAction("خروج نهائي", self._quit_from_tray)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda why: self._show_from_tray()
            if why in (QtWidgets.QSystemTrayIcon.Trigger,
                       QtWidgets.QSystemTrayIcon.DoubleClick) else None)
        self._tray = tray
        return tray

    def _hide_to_tray(self):
        try:
            # ما لم يُرحَّل في الشاشات يُحفظ كما عند الإغلاق
            from ui.widgets.draft_keeper import flush_all
            flush_all()
        except Exception:
            pass
        tray = self._ensure_tray()
        tray.show()
        self.hide()
        if not self.__dict__.get("_tray_told"):
            self._tray_told = True
            tray.showMessage("نظام محاسبة الذهب", "التطبيق يعمل في الخلفية",
                             QtWidgets.QSystemTrayIcon.Information, 5000)

    def _show_from_tray(self):
        self.showMaximized()
        from ui.widgets import fill_screen
        fill_screen.keep(self)
        self.raise_()
        self.activateWindow()

    def _quit_from_tray(self):
        self._quitting = True
        self.showNormal()
        self.close()
        tray = self.__dict__.get("_tray")
        if tray is not None:
            tray.hide()
        QtWidgets.QApplication.instance().quit()

    def closeEvent(self, event):
        # 5.8.5: زرّ الإغلاق والرابط مفعّل ⇒ البرنامج يبقى في الخلفية (بجوار
        # الساعة) فلا يتوقف الرابط — والخروج النهائي من قائمة الأيقونة
        if event.spontaneous() and not self.__dict__.get("_quitting") \
                and self._keep_in_background():
            event.ignore()
            self._hide_to_tray()
            return
        # ضمان أخير: يُحفظ ترتيب القائمة وأسماؤها قبل الإغلاق
        try:
            self._save_nav_layout()
        except Exception:
            pass
        try:
            # 5.0: ما لم يُرحَّل في الشاشات الحيّة يُحفظ قبل نسخة الإغلاق
            from ui.widgets.draft_keeper import flush_all
            flush_all()
        except Exception:
            pass
        sent = None
        try:
            # 5.12.135: آخر ما أُدخل يصل النسخة السحابية للرابط قبل الإغلاق —
            # والنافذة مخفيّة فلا ينتظر المستخدم (ثوانٍ معدودة على الأكثر)
            if not self.__dict__.get("_fast_exit"):
                from services import link_cloud
                sent = link_cloud.flush()
                if sent is not None:
                    self.hide()
        except Exception:
            pass
        try:
            # خادم صور الموديلات يُغلق مع النظام — فلا يبقى منفذ
            # مفتوحاً بعد الخروج.
            from services import photo_server
            photo_server.stop()
        except Exception:
            pass
        try:
            g = getattr(self, "_guard", None)
            if g is not None:
                g.stop()
        except Exception:
            pass
        try:
            # نسخة الإغلاق: لا تُحفظ إن لم يتغيّر شيء منذ آخر نسخة — ولا
            # عند إعادة التشغيل بعد تحديث (نسختُه أُخذت قبل التثبيت)
            if not self.__dict__.get("_fast_exit"):
                from services import storage
                storage.make_backup("exit")
        except Exception:
            pass
        try:
            # 5.12.37: آخر ما أُدخل يصل الفلاشة قبل الإغلاق
            if not self.__dict__.get("_fast_exit"):
                from services import usb_mirror
                usb_mirror.sync_last()
        except Exception:
            pass
        if sent is not None:
            sent()
        try:
            with db() as conn:
                log_action(conn, self.user["username"], "logout", "users",
                           self.user["id"], "")
        except Exception:
            pass
        event.accept()
