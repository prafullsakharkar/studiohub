"""
Who reviews a task by default (CR-75, DECISIONS D-51).

For a task without a reviewer the first that fits is used:

1. the project's rule for the task's type;
2. the project's rule for the task's department, in any case (CR-94, Q-94-2);
3. the project's rule for every other task;
4. for an asset's task, the project's CG supervisor (CR-94, Q-94-1);
5. the project's supervisor, the VFX supervisor (Q-75-1 = A).

A candidate fits when they are not the task's assignee (nobody approves their own work, D-47) and
an active internal member of the project who sees the task: a membership covering the whole project,
or, for a type's own rule, one narrowed to that task's department. A membership bound to a show or
naming a vendor or client never fits: the reviewer would not see every task the rule covers.
"""

from __future__ import annotations

from typing import Any

from apps.production.models import ProjectDefaultReviewer
from apps.production.models.project_membership import ProjectMembership


def _key(text: Any) -> str:
    return str(text or "").strip().lower()


class ReviewerPicker:
    """The rules of one project, read once; ``pick`` answers per task without another query per rule."""

    def __init__(self, project: Any):
        self.project = project
        #: by task type id, and ``None`` for every other task
        self.rules: dict[Any, Any] = {}
        #: by department, lower case (CR-94)
        self.departments: dict[str, Any] = {}
        for rule in ProjectDefaultReviewer.objects.filter(project=project).select_related(
            "reviewer"
        ):
            if rule.task_type_id is None and rule.department:  # pyright: ignore[reportAttributeAccessIssue]
                self.departments[_key(rule.department)] = rule.reviewer
            else:
                self.rules[rule.task_type_id] = rule.reviewer  # pyright: ignore[reportAttributeAccessIssue]
        self._reach: dict[Any, tuple[bool, set[str]]] = {}

    def _memberships(self, user_id: Any) -> tuple[bool, set[str]]:
        """(covers the whole project, the departments it is narrowed to), for ``user_id``."""
        if user_id not in self._reach:
            rows = ProjectMembership.objects.filter(
                project=self.project,
                user_id=user_id,
                is_deleted=False,
                status__iexact="active",
                vendor_id="",
                client_id="",
                show__isnull=True,
            ).values_list("department", "department_id")
            whole = False
            departments: set[str] = set()
            for name, department_id in rows:
                if not name and not department_id:
                    whole = True
                elif name:
                    departments.add(_key(name))
            self._reach[user_id] = (whole, departments)
        return self._reach[user_id]

    def fits(self, user: Any, *, department: Any = "", whole_project: bool = False) -> bool:
        """Whether ``user`` may be a default reviewer of a task of ``department``."""
        if user is None or not getattr(user, "is_active", False):
            return False
        whole, departments = self._memberships(user.pk)
        if whole:
            return True
        return not whole_project and bool(_key(department)) and _key(department) in departments

    def pick(
        self,
        *,
        task_type: Any = None,
        department: Any = "",
        assignee: Any = None,
        asset: bool = False,
    ) -> Any:
        """The default reviewer of a task with these values (``asset``: an asset's task), or ``None``."""
        type_id = getattr(task_type, "pk", task_type)
        department = department or getattr(task_type, "department_name", "")
        assignee_id = getattr(assignee, "pk", assignee)
        candidates = []
        if type_id is not None and type_id in self.rules:
            candidates.append((self.rules[type_id], False))
        if _key(department) in self.departments:
            candidates.append((self.departments[_key(department)], False))
        if None in self.rules:
            candidates.append((self.rules[None], True))
        if asset:
            candidates.append((getattr(self.project, "cg_supervisor", None), True))
        candidates.append((getattr(self.project, "supervisor", None), True))
        for user, whole_project in candidates:
            if user is None or user.pk == assignee_id:
                continue
            if self.fits(user, department=department, whole_project=whole_project):
                return user
        return None

    def supervisor(self, field: str = "supervisor") -> Any:
        """The project's ``supervisor`` (or ``cg_supervisor``) when they may stand in as a default, else ``None``."""
        user = getattr(self.project, field, None)
        return user if self.fits(user, whole_project=True) else None


class DefaultReviewerSelector:
    @staticmethod
    def rules(project: Any):
        return (
            ProjectDefaultReviewer.objects.filter(project=project)
            .select_related("task_type", "reviewer__profile")
            .order_by("task_type__name", "department")
        )

    @staticmethod
    def for_task(task: Any) -> Any:
        """The default reviewer of ``task`` now, or ``None``."""
        return ReviewerPicker(task.project).pick(
            task_type=task.task_type,
            department=task.department,
            assignee=task.assignee_id,
            asset=task.asset_id is not None,
        )
