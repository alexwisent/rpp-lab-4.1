"""BPMN-схема процесса «Бронирование переговорной» (предметная область 2)."""

from bpmn_gen import Diagram

d = Diagram("Бронирование переговорной комнаты", "Process_Booking")
W = 2200
d.pool("P_Emp", "Сотрудник", 20, 20, W, 60, collapsed=True)
d.pool("P_Office", "Компания", 20, 140, W, 740)
d.lane("Lane_Head", "Руководитель подразделения", 50, 140, W - 30, 170)
d.lane("Lane_Sys", "Система бронирования", 50, 310, W - 30, 390)
d.lane("Lane_Admin", "Администратор офиса", 50, 700, W - 30, 180)

HD, SY, AD = "Lane_Head", "Lane_Sys", "Lane_Admin"
M, S1, S2, S3, A = 225, 390, 500, 610, 770
NO = (0, 0, "none")

# ---------- проверка заявки
d.event("Start", "Заявка получена", 140, S2, SY, "start", "message")
d.task("T_Check", "Проверить занятость комнаты и ограничения", 260, S2, SY, "service")
d.gateway("G_Check", "Заявку можно\nпринять?", 390, S2, SY, label=(26, -14, "start"))
d.event("E_Busy", "Заявка отклонена: комната занята", 390, S1, SY, "end", "message", label=(24, 4, "start"))
d.event("E_NoShows", "Заявка отклонена: ограничение по неявкам", 390, S3, SY, "end", "message",
        label=(24, 4, "start"))

# ---------- согласование
d.gateway("G_Approval", "Нужно согласование?\n(> 10 чел. или > 4 ч)", 540, S2, SY, label=(0, 55, "middle"))
d.task("T_Approve", "Согласовать бронь", 540, M, HD, "user")
d.event("B_24h", "24 часа", 588, M + 31, HD, "boundary", "timer", attached_to="T_Approve", label=NO)
d.event("E_Timeout", "Заявка отклонена: нет ответа руководителя", 640, S1, SY, "end", "message",
        label=(0, 34, "middle"))
d.gateway("G_Decision", "Решение руководителя?", 720, M, HD, label=(0, -31, "middle"))
d.event("E_Declined", "Заявка отклонена руководителем", 840, M, HD, "end", "message")
d.gateway("G_Merge", "", 720, S2, SY)

# ---------- параллельное подтверждение
d.gateway("P_Split", "", 820, S2, SY, "parallel")
d.task("T_Room", "Подтвердить бронь комнаты", 960, S2, SY, "service")
d.gateway("G_Equip", "Нужно оборудование\nили кейтеринг?", 900, A - 10, AD, label=(0, -30, "middle"))
d.task("T_Order", "Подтвердить заказ оборудования и кейтеринга", 1040, A - 10, AD, "user", w=140)
d.gateway("G_EquipMerge", "", 1170, A - 10, AD)
d.gateway("P_Join", "", 1290, S2, SY, "parallel")

# ---------- встреча
d.task("T_Notify", "Уведомить сотрудника о брони", 1410, S2, SY, "send")
d.task("T_WaitStart", "Ожидать начала встречи", 1560, S2, SY)
d.event("B_Cancel", "Отмена брони", 1530, S2 - 31, SY, "boundary", "message",
        attached_to="T_WaitStart", label=NO)
d.task("T_Cancel", "Отменить бронь", 1680, S1, SY, "service")
d.event("E_Cancelled", "Бронь отменена", 1800, S1, SY, "end", label=(24, 4, "start"))
d.task("T_WaitCheckIn", "Ожидать отметку сотрудника", 1730, S2, SY, "receive", w=140)
d.event("B_15m", "15 минут", 1785, S2 + 31, SY, "boundary", "timer", attached_to="T_WaitCheckIn", label=NO)
d.task("T_NoShow", "Снять бронь и учесть неявку", 1880, S3, SY, "service")
d.event("E_NoShow", "Бронь снята: неявка", 2010, S3, SY, "end")
d.event("IT_End", "Окончание встречи", 1860, S2, SY, "intermediate", "timer", label=(0, -26, "middle"))
d.task("T_Free", "Освободить комнату", 1980, S2, SY, "service")
d.event("E_Done", "Встреча проведена, комната освобождена", 2110, S2, SY, "end")
d.note("Задача завершается в момент начала встречи", 1495, 560, 150)

# ---------- потоки управления
f = d.flow
f("Start", "T_Check", [d.Rt("Start"), d.L("T_Check")])
f("T_Check", "G_Check", [d.Rt("T_Check"), d.L("G_Check")])
f("G_Check", "E_Busy", [d.T("G_Check"), d.B("E_Busy")], "комната занята", (398, 450, "start"))
f("G_Check", "E_NoShows", [d.B("G_Check"), d.T("E_NoShows")], "3 неявки за месяц и > 10 мест",
  (398, 586, "start"))
f("G_Check", "G_Approval", [d.Rt("G_Check"), d.L("G_Approval")], "иначе", (425, 517, "start"), default=True)
f("G_Approval", "T_Approve", [d.T("G_Approval"), d.B("T_Approve")], "да",
  (548, 300, "start"))
f("G_Approval", "G_Merge", [d.Rt("G_Approval"), d.L("G_Merge")], "нет", (568, 492, "start"))
f("B_24h", "E_Timeout", [d.B("B_24h"), (588, S1), d.L("E_Timeout")], "24 часа", (596, 335, "start"))
f("T_Approve", "G_Decision", [d.Rt("T_Approve"), d.L("G_Decision")])
f("G_Decision", "E_Declined", [d.Rt("G_Decision"), d.L("E_Declined")], "отказ", (748, M - 7, "start"))
f("G_Decision", "G_Merge", [d.B("G_Decision"), d.T("G_Merge")], "одобрено", (728, 300, "start"))
f("G_Merge", "P_Split", [d.Rt("G_Merge"), d.L("P_Split")])
f("P_Split", "T_Room", [d.Rt("P_Split"), d.L("T_Room")])
f("P_Split", "G_Equip", [d.B("P_Split"), (820, A - 10), d.L("G_Equip")])
f("G_Equip", "T_Order", [d.Rt("G_Equip"), d.L("T_Order")], "да", (928, A - 17, "start"))
f("G_Equip", "G_EquipMerge", [d.B("G_Equip"), (900, 840), (1170, 840), d.B("G_EquipMerge")],
  "нет", (908, 830, "start"))
f("T_Order", "G_EquipMerge", [d.Rt("T_Order"), d.L("G_EquipMerge")])
f("T_Room", "P_Join", [d.Rt("T_Room"), d.L("P_Join")])
f("G_EquipMerge", "P_Join", [d.Rt("G_EquipMerge"), (1290, A - 10), d.B("P_Join")])
f("P_Join", "T_Notify", [d.Rt("P_Join"), d.L("T_Notify")])
f("T_Notify", "T_WaitStart", [d.Rt("T_Notify"), d.L("T_WaitStart")])
f("B_Cancel", "T_Cancel", [d.T("B_Cancel"), (1530, S1), d.L("T_Cancel")])
f("T_Cancel", "E_Cancelled", [d.Rt("T_Cancel"), d.L("E_Cancelled")])
f("T_WaitStart", "T_WaitCheckIn", [d.Rt("T_WaitStart"), d.L("T_WaitCheckIn")])
f("B_15m", "T_NoShow", [d.B("B_15m"), (1785, S3), d.L("T_NoShow")], "15 минут", (1793, 575, "start"))
f("T_NoShow", "E_NoShow", [d.Rt("T_NoShow"), d.L("E_NoShow")])
f("T_WaitCheckIn", "IT_End", [d.Rt("T_WaitCheckIn"), d.L("IT_End")])
f("IT_End", "T_Free", [d.Rt("IT_End"), d.L("T_Free")])
f("T_Free", "E_Done", [d.Rt("T_Free"), d.L("E_Done")])

# ---------- потоки сообщений
m = d.message
m("P_Emp", "Start", [(140, 80), d.T("Start")], "заявка", (146, 103, "start"))
m("E_NoShows", "P_Emp", [d.L("E_NoShows"), (330, S3), (330, 80)], "отказ: неявки", (324, 125, "end"))
m("E_Busy", "P_Emp", [d.T("E_Busy"), (390, 80)], "отказ: занята", (396, 103, "start"))
m("E_Timeout", "P_Emp", [d.T("E_Timeout"), (640, 80)], "отказ: нет ответа", (646, 103, "start"))
m("E_Declined", "P_Emp", [d.T("E_Declined"), (840, 80)], "отказ руководителя", (846, 125, "start"))
m("T_Notify", "P_Emp", [d.T("T_Notify"), (1410, 80)], "бронь подтверждена", (1404, 103, "end"))
m("P_Emp", "B_Cancel", [(1475, 80), (1521, 455)], "отмена брони", (1494, 125, "start"))
m("P_Emp", "T_WaitCheckIn", [(1770, 80), (1770, S2 - 31)], "отметка о начале", (1776, 103, "start"))

if __name__ == "__main__":
    open("booking.bpmn", "w").write(d.to_bpmn())
    open("booking.svg", "w").write(d.to_svg())
    print("ok", len(d.nodes), "элементов,", len(d.flows), "потоков,", len(d.messages), "сообщений")
