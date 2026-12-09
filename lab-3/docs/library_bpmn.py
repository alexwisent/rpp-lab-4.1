"""BPMN-схема процесса «Выдача книги» (предметная область 1, библиотека)."""

from bpmn_gen import Diagram

d = Diagram("Выдача книги", "Process_Lending")
W = 2210
# пулы и дорожки
d.pool("P_Reader", "Читатель", 20, 20, W, 60, collapsed=True)
d.pool("P_Library", "Библиотека", 20, 140, W, 930)
d.lane("Lane_Librarian", "Библиотекарь", 50, 140, W - 30, 230)
d.lane("Lane_IS", "Информационная система", 50, 370, W - 30, 700)
d.pool("P_Admin", "Администрация библиотеки", 20, 1110, W, 60, collapsed=True)

LB, IS = "Lane_Librarian", "Lane_IS"
L1, L2 = 200, 310                         # ряды дорожки библиотекаря
R1, R2, R3, R4, R5, R6 = 435, 530, 640, 760, 880, 1000   # ряды дорожки системы
NO = (0, 0, "none")

# ---------- бронирование
d.event("Start", "Запрос на бронирование получен", 140, R3, IS, "start", "message", label=(0, 34, "middle"))
d.task("T_Reserve", "Забронировать книгу", 260, R3, IS, "service")
d.task("T_WaitReader", "Ожидать читателя", 420, R3, IS, "receive")
d.event("B_Res", "3 рабочих дня", 420, R3 + 31, IS, "boundary", "timer",
        attached_to="T_WaitReader", label=(24, 22, "start"))
d.gateway("G_Queue", "Есть очередь на книгу?", 420, R4, IS, label=(-30, 4, "end"))
d.task("T_Next", "Передать книгу следующему читателю", 570, R4, IS, "service")
d.event("E_Next", "Бронь снята: книга передана следующему читателю", 700, R4, IS, "end")
d.task("T_Fund", "Вернуть книгу в фонд", 420, R5, IS, "service")
d.event("E_Fund", "Бронь снята: книга в фонде", 550, R5, IS, "end")

# ---------- проверка задолженности и выдача
d.task("T_Debt", "Проверить задолженность читателя", 570, L2, LB, "user")
d.gateway("G_Debt", "Есть задолженность?", 700, L2, LB, label=(0, 42, "middle"))
d.task("T_Refuse", "Отказать в выдаче", 700, L1, LB, "send")
d.event("E_Refused", "Выдача отклонена: задолженность", 830, L1, LB, "end")
d.gateway("P_Split", "", 810, L2, LB, "parallel")
d.task("T_HandOver", "Выдать книгу читателю", 930, L2, LB, "user")
d.task("T_Register", "Зарегистрировать выдачу на 14 дней", 930, R3, IS, "service")
d.gateway("P_Join", "", 1050, R3, IS, "parallel")

# ---------- ожидание возврата, продление (цикл)
d.gateway("G_Loop", "", 1160, R3, IS)
d.task("T_Wait", "Ожидать возврат книги", 1390, R3, IS, "receive", w=160)
d.event("B_Ext", "Запрос на продление", 1352, R3 - 31, IS, "boundary", "message",
        attached_to="T_Wait", label=NO)
d.gateway("G_Ext", "Продление\nвозможно?", 1280, R2, IS, label=(-8, -35, "end"))
d.task("T_Extend", "Продлить срок на 7 дней", 1160, R2, IS, "service")
d.task("T_RefuseExt", "Отказать в продлении", 1160, R1, IS, "send")

# ---------- таймеры на «Ожидать возврат книги»
d.event("B_Esc", "срок + 30 дней", 1340, R3 + 31, IS, "boundary", "timer", attached_to="T_Wait", label=NO)
d.event("B_Due", "срок возврата истёк", 1390, R3 + 31, IS, "boundary", "timer", attached_to="T_Wait",
        interrupting=False, label=NO)
d.event("B_Rem", "за 2 дня до срока", 1440, R3 + 31, IS, "boundary", "timer", attached_to="T_Wait",
        interrupting=False, label=NO)
d.task("T_Remind", "Отправить напоминание", 1630, R4, IS, "send")
d.event("E_Remind", "Напоминание отправлено", 1760, R4, IS, "end")
d.task("T_Overdue", "Зафиксировать просрочку", 1630, R5, IS, "service")
d.event("E_Overdue", "Просрочка зафиксирована", 1760, R5, IS, "end")
d.task("T_Block", "Заблокировать читательский билет", 1630, R6, IS, "service")
d.task("T_Case", "Передать дело администрации", 1790, R6, IS, "send")
d.event("E_Case", "Дело передано администрации", 1920, R6, IS, "end")

# ---------- возврат
d.task("T_Inspect", "Осмотреть книгу", 1610, L2, LB, "user")
d.gateway("G_Damage", "Есть повреждения?", 1740, L2, LB, label=(0, 42, "middle"))
d.task("T_Act", "Составить акт о повреждении", 1740, L1, LB, "user")
d.gateway("G_DmgMerge", "", 1870, L2, LB)
d.task("T_Close", "Закрыть выдачу и начислить штраф", 2000, R3, IS, "service")
d.event("E_Returned", "Книга возвращена", 2130, R3, IS, "end")

# ---------- потоки управления
f, n = d.flow, d.nodes
f("Start", "T_Reserve", [d.Rt("Start"), d.L("T_Reserve")])
f("T_Reserve", "T_WaitReader", [d.Rt("T_Reserve"), d.L("T_WaitReader")])
f("B_Res", "G_Queue", [d.B("B_Res"), d.T("G_Queue")])
f("G_Queue", "T_Next", [d.Rt("G_Queue"), d.L("T_Next")], "да", (452, R4 - 7, "start"))
f("T_Next", "E_Next", [d.Rt("T_Next"), d.L("E_Next")])
f("G_Queue", "T_Fund", [d.B("G_Queue"), d.T("T_Fund")], "нет", (428, R4 + 45, "start"))
f("T_Fund", "E_Fund", [d.Rt("T_Fund"), d.L("E_Fund")])
f("T_WaitReader", "T_Debt", [d.Rt("T_WaitReader"), (570, R3), d.B("T_Debt")])
f("T_Debt", "G_Debt", [d.Rt("T_Debt"), d.L("G_Debt")])
f("G_Debt", "T_Refuse", [d.T("G_Debt"), d.B("T_Refuse")], "да", (708, L2 - 38, "start"))
f("T_Refuse", "E_Refused", [d.Rt("T_Refuse"), d.L("E_Refused")])
f("G_Debt", "P_Split", [d.Rt("G_Debt"), d.L("P_Split")], "нет", (728, L2 - 7, "start"))
f("P_Split", "T_HandOver", [d.Rt("P_Split"), d.L("T_HandOver")])
f("P_Split", "T_Register", [d.B("P_Split"), (810, R3), d.L("T_Register")])
f("T_HandOver", "P_Join", [d.Rt("T_HandOver"), (1050, L2), d.T("P_Join")])
f("T_Register", "P_Join", [d.Rt("T_Register"), d.L("P_Join")])
f("P_Join", "G_Loop", [d.Rt("P_Join"), d.L("G_Loop")])
f("G_Loop", "T_Wait", [d.Rt("G_Loop"), d.L("T_Wait")])
f("B_Ext", "G_Ext", [d.T("B_Ext"), (1352, R2), d.Rt("G_Ext")])
f("G_Ext", "T_Extend", [d.L("G_Ext"), d.Rt("T_Extend")], "да", (1238, R2 + 15, "middle"))
f("G_Ext", "T_RefuseExt", [d.T("G_Ext"), (1280, R1), d.Rt("T_RefuseExt")], "нет", (1288, R1 + 40, "start"))
f("T_Extend", "G_Loop", [d.B("T_Extend"), d.T("G_Loop")])
f("T_RefuseExt", "G_Loop", [d.L("T_RefuseExt"), (1085, R1), (1085, R3 + 50), (1160, R3 + 50), d.B("G_Loop")])
f("B_Rem", "T_Remind", [d.B("B_Rem"), (1440, R4), d.L("T_Remind")], "за 2 дня до срока", (1448, R4 - 7, "start"))
f("T_Remind", "E_Remind", [d.Rt("T_Remind"), d.L("E_Remind")])
f("B_Due", "T_Overdue", [d.B("B_Due"), (1390, R5), d.L("T_Overdue")], "срок возврата истёк", (1398, R5 - 7, "start"))
f("T_Overdue", "E_Overdue", [d.Rt("T_Overdue"), d.L("E_Overdue")])
f("B_Esc", "T_Block", [d.B("B_Esc"), (1340, R6), d.L("T_Block")], "срок + 30 дней", (1348, R6 - 7, "start"))
f("T_Block", "T_Case", [d.Rt("T_Block"), d.L("T_Case")])
f("T_Case", "E_Case", [d.Rt("T_Case"), d.L("E_Case")])
f("T_Wait", "T_Inspect", [d.Rt("T_Wait"), (1610, R3), d.B("T_Inspect")])
f("T_Inspect", "G_Damage", [d.Rt("T_Inspect"), d.L("G_Damage")])
f("G_Damage", "T_Act", [d.T("G_Damage"), d.B("T_Act")], "да", (1748, L2 - 38, "start"))
f("G_Damage", "G_DmgMerge", [d.Rt("G_Damage"), d.L("G_DmgMerge")], "нет", (1768, L2 - 7, "start"))
f("T_Act", "G_DmgMerge", [d.Rt("T_Act"), (1870, L1), d.T("G_DmgMerge")])
f("G_DmgMerge", "T_Close", [d.Rt("G_DmgMerge"), (2000, L2), d.T("T_Close")])
f("T_Close", "E_Returned", [d.Rt("T_Close"), d.L("E_Returned")])

# ---------- потоки сообщений
m = d.message
m("P_Reader", "Start", [(140, 80), d.T("Start")], "запрос на бронь", (146, 103, "start"))
m("T_Reserve", "P_Reader", [d.T("T_Reserve"), (260, 80)], "бронь оформлена", (266, 125, "start"))
m("P_Reader", "T_WaitReader", [(420, 80), d.T("T_WaitReader")], "читатель пришёл", (426, 103, "start"))
m("T_Refuse", "P_Reader", [d.T("T_Refuse"), (700, 80)], "отказ в выдаче", (706, 103, "start"))
m("T_RefuseExt", "P_Reader", [d.T("T_RefuseExt"), (1160, 80)], "отказ в продлении", (1166, 103, "start"))
m("P_Reader", "B_Ext", [(1410, 80), (1363, 627)], "запрос на продление", (1300, 125, "middle"))
m("P_Reader", "T_Wait", [(1455, 80), (1455, R3 - 31)], "книга", (1461, 103, "start"))
m("T_Remind", "P_Reader", [(1650, R4 - 31), (1650, R4 - 50), (2195, R4 - 50), (2195, 80)],
  "напоминание", (2189, 103, "end"))
m("T_Case", "P_Admin", [d.B("T_Case"), (1790, 1110)], "дело о невозврате", (1796, 1093, "start"))

if __name__ == "__main__":
    open("library_lending.bpmn", "w").write(d.to_bpmn())
    open("library_lending.svg", "w").write(d.to_svg())
    print("ok", len(d.nodes), "элементов,", len(d.flows), "потоков,", len(d.messages), "сообщений")
