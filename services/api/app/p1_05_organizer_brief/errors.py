"""Доменные ошибки P1-05: код, HTTP-статус и понятное русское сообщение."""

from __future__ import annotations

from typing import Any


class P105Error(Exception):
    code = "p1_05_error"
    status = 400
    message = "Запрос не выполнен."

    def __init__(self, message: str | None = None, **details: Any) -> None:
        self.message = message or type(self).message
        self.details = details
        super().__init__(self.message)


class UnsafeDatabaseUrlError(P105Error):
    code = "unsafe_database_url"


class AccessForbidden(P105Error):
    code = "role_not_allowed"
    status = 403
    message = "Это действие доступно только организатору этой организации."


class OrganizationNotConfirmed(P105Error):
    code = "membership_not_confirmed"
    status = 403
    message = "Членство в этой организации не подтверждено."


class BriefNotFound(P105Error):
    """Единый ответ и для чужого, и для несуществующего брифа."""

    code = "brief_not_found"
    status = 404
    message = "Бриф не найден."


class VersionRequired(P105Error):
    code = "version_required"
    status = 428
    message = "Укажите версию черновика, которую вы редактировали."


class VersionConflict(P105Error):
    code = "version_conflict"
    status = 409
    message = "Черновик уже изменён в другом окне. Загрузите последнюю версию и повторите правки."


class ContentRejected(P105Error):
    """Содержимое нельзя сохранить даже как черновик."""

    code = "content_rejected"
    status = 422
    message = "Черновик не сохранён: исправьте отмеченные поля."


class IncompatibleCombination(ContentRejected):
    code = "incompatible_combination"
    message = "Черновик не сохранён: дисциплина, способ буксировки и установка не сочетаются."


class NotReadyForApproval(P105Error):
    code = "not_ready_for_approval"
    status = 409
    message = "Запросить согласование пока нельзя."


class ApprovalStateError(P105Error):
    code = "approval_state"
    status = 409
    message = "Запрос на согласование уже неактуален."


class AdapterRefused(P105Error):
    """Обмен P1-04 v2 невозможен без потери данных или для этого брифа не разрешён."""

    code = "p1_04_exchange_refused"
    status = 409


class MultiDisciplineUnsupported(AdapterRefused):
    code = "multi_discipline_unsupported"


class DisciplineUnsupported(AdapterRefused):
    code = "discipline_unsupported_by_p1_04_v2"
