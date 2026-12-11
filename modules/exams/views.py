import json
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, RequestDataTooBig, ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_http_methods, require_POST
from formtools.preview import FormPreview
from formtools.utils import form_hmac

from modules.courses.services import learner_enrollments
from modules.courses.views import context, managed_course
from modules.identity.throttle import allow_attempt

from .forms import ChoiceFormSet, ExamForm, QuestionForm, StartForm, answer_form_class, form_answers
from .models import Attempt, Exam, Question
from .services import (
    RevisionConflict,
    delete_question,
    get_attempt,
    publish_exam,
    require_manager,
    save_answers,
    save_exam,
    save_question,
    start_attempt,
)


def private(response):
    response["Cache-Control"] = "no-store, private"
    response["Referrer-Policy"] = "same-origin"
    return response


def require_sms(request):
    if request.session.get("auth_method") != "sms" or not request.user.is_verified():
        raise PermissionDenied


def managed_exam(request, organization_id, course_id, exam_id):
    course = managed_course(request, organization_id, course_id)
    exam = get_object_or_404(Exam, pk=exam_id, course=course)
    require_manager(request.user, exam)
    return course, exam


def management_limit(request, course):
    if not allow_attempt(f"exam-management:{request.user.pk}:{course.pk}", 120):
        return private(HttpResponse("تعداد درخواست‌ها بیش از حد مجاز است", status=429))


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def manage(request, organization_id, course_id, exam_id=None):
    course = managed_course(request, organization_id, course_id)
    exam = get_object_or_404(Exam, pk=exam_id, course=course) if exam_id else Exam(course=course)
    require_manager(request.user, exam)
    form = ExamForm(request.POST or None, instance=exam)
    if request.method == "POST":
        limited = management_limit(request, course)
        if limited:
            return limited
        if form.is_valid():
            try:
                exam = save_exam(request.user, course.pk, form.cleaned_data, exam_id)
                messages.success(
                    request, "پیش‌نویس آزمون ذخیره شد؛ سؤال‌ها را اضافه و سپس منتشر کنید"
                )
                return redirect(
                    "exams:manage",
                    organization_id=organization_id,
                    course_id=course_id,
                    exam_id=exam.pk,
                )
            except ValidationError as error:
                form.add_error(None, error)
    return private(
        render(
            request,
            "exams/manage.html",
            {
                **context(request, course),
                "exam": exam,
                "saved": bool(exam_id),
                "form": form,
                "questions": exam.questions.prefetch_related("choices")
                if exam.pk and exam_id
                else [],
                "exams": course.exams.all(),
            },
        )
    )


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def question_edit(request, organization_id, course_id, exam_id, question_id=None):
    course, exam = managed_exam(request, organization_id, course_id, exam_id)
    if exam.status != Exam.Status.DRAFT:
        raise PermissionDenied
    question = (
        get_object_or_404(Question, pk=question_id, exam=exam)
        if question_id
        else Question(exam=exam)
    )
    form = QuestionForm(request.POST or None, instance=question)
    initial = (
        [{"text": c.text, "is_correct": c.is_correct} for c in question.choices.all()]
        if question_id
        else None
    )
    choices = ChoiceFormSet(request.POST or None, initial=initial, prefix="choices")
    if request.method == "POST":
        limited = management_limit(request, course)
        if limited:
            return limited
        if form.is_valid() and choices.is_valid():
            values = [
                {
                    "text": f.cleaned_data["text"],
                    "is_correct": f.cleaned_data.get("is_correct", False),
                }
                for f in choices.forms
                if f.cleaned_data and not f.cleaned_data.get("DELETE")
            ]
            try:
                save_question(request.user, exam.pk, form.cleaned_data, values, question_id)
                messages.success(request, "سؤال و گزینه‌ها ذخیره شدند")
                return redirect(
                    "exams:manage",
                    organization_id=organization_id,
                    course_id=course_id,
                    exam_id=exam.pk,
                )
            except ValidationError as error:
                form.add_error(None, error)
    return private(
        render(
            request,
            "exams/question.html",
            {
                **context(request, course),
                "exam": exam,
                "question": question,
                "form": form,
                "choices": choices,
            },
        )
    )


@login_required(login_url="portal:management_login")
@require_POST
def action(request, organization_id, course_id, exam_id, action):
    course, exam = managed_exam(request, organization_id, course_id, exam_id)
    limited = management_limit(request, course)
    if limited:
        return limited
    if action not in ("publish", "archive", "delete-question"):
        raise Http404
    try:
        if action == "delete-question":
            delete_question(request.user, exam.pk, uuid.UUID(request.POST.get("question_id", "")))
        else:
            publish_exam(request.user, exam.pk, archive=action == "archive")
        messages.success(request, "تغییر آزمون ثبت شد")
    except (ValidationError, ValueError, Question.DoesNotExist) as error:
        messages.error(
            request,
            "; ".join(error.messages) if isinstance(error, ValidationError) else "سؤال معتبر نیست",
        )
    return redirect(
        "exams:manage", organization_id=organization_id, course_id=course_id, exam_id=exam.pk
    )


@login_required(login_url="portal:login")
@require_http_methods(["GET", "POST"])
def enter(request, exam_id):
    require_sms(request)
    exam = get_object_or_404(
        Exam.objects.select_related("course__organization"),
        pk=exam_id,
        course__in=learner_enrollments(request.user).values("course_id"),
        status=Exam.Status.PUBLISHED,
    )
    form = StartForm(
        request.POST or None,
        initial={"phone": request.user.phone, "display_name": request.user.get_full_name()},
    )
    existing = Attempt.objects.filter(exam=exam, user=request.user).first()
    if request.method == "POST":
        if not allow_attempt(f"exam-start:{request.user.pk}", 30):
            return private(HttpResponse(status=429))
        if form.is_valid():
            try:
                attempt = start_attempt(request.user, exam.pk, **form.cleaned_data)
                return redirect("exams:attempt", attempt_id=attempt.pk)
            except ValidationError as error:
                form.add_error(None, error)
    return private(
        render(
            request,
            "exams/enter.html",
            {"exam": exam, "course": exam.course, "form": form, "existing": existing},
        )
    )


class ExamPreview(FormPreview):
    form_template = "exams/attempt.html"
    preview_template = "exams/review.html"

    def __init__(self, attempt):
        super().__init__(answer_form_class(attempt.exam))
        self.attempt = attempt

    def get_initial(self, request):
        initial = {"revision": self.attempt.revision}
        for answer in self.attempt.answers.select_related("question"):
            initial["q_" + answer.question_id.hex] = (
                answer.selected_ids
                if answer.question.kind == Question.Kind.MULTIPLE
                else next(iter(answer.selected_ids), "")
            )
        return initial

    def get_context(self, request, form):
        rows = []
        for field in form:
            if field.name != "revision":
                value = field.value() or []
                selected = value if isinstance(value, list) else [value]
                rows.append(
                    {
                        "label": field.label,
                        "selected": [text for key, text in field.field.choices if key in selected],
                    }
                )
        return {
            **super().get_context(request, form),
            "attempt": self.attempt,
            "exam": self.attempt.exam,
            "course": self.attempt.exam.course,
            "server_now": timezone.now().isoformat(),
            "deadline": self.attempt.deadline.isoformat(),
            "preview_answers": rows,
        }

    def security_hash(self, request, form):
        return salted_hmac(
            "lms.exam.preview",
            f"{self.attempt.pk}:{request.user.pk}:{form_hmac(form)}",
            algorithm="sha256",
        ).hexdigest()

    def process_preview(self, request, form, context):
        attempt = save_answers(
            request.user,
            self.attempt.pk,
            form_answers(form.cleaned_data),
            form.cleaned_data["revision"],
            check_only=True,
        )
        if attempt.status != Attempt.Status.ACTIVE:
            raise ValidationError("زمان پاسخ‌گویی پایان یافته است")

    def done(self, request, cleaned_data):
        save_answers(
            request.user,
            self.attempt.pk,
            form_answers(cleaned_data),
            cleaned_data["revision"],
            submit=True,
        )
        return redirect("exams:result", attempt_id=self.attempt.pk)


@login_required(login_url="portal:login")
@require_http_methods(["GET", "POST"])
def attempt_panel(request, attempt_id):
    require_sms(request)
    try:
        attempt = get_attempt(request.user, attempt_id)
    except Attempt.DoesNotExist:
        raise Http404 from None
    if attempt.status != Attempt.Status.ACTIVE:
        return redirect("exams:result", attempt_id=attempt.pk)
    if request.method == "POST" and not allow_attempt(f"exam-form:{request.user.pk}", 120):
        return private(HttpResponse(status=429))
    try:
        return private(ExamPreview(attempt)(request))
    except RevisionConflict:
        return private(render(request, "exams/conflict.html", {"attempt": attempt}, status=409))
    except ValidationError:
        messages.error(request, "پاسخ‌گویی تأیید نشد؛ زمان و وضعیت آزمون را دوباره بررسی کنید")
        return redirect("exams:attempt", attempt_id=attempt.pk)


@login_required(login_url="portal:login")
@require_POST
def autosave(request, attempt_id):
    require_sms(request)
    if not allow_attempt(f"exam-autosave:{request.user.pk}", 240):
        return private(JsonResponse({"error": "rate_limit"}, status=429))
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > 65536 or len(request.body) > 65536:
            return private(JsonResponse({"error": "too_large"}, status=413))
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
        attempt = save_answers(request.user, attempt_id, data.get("answers"), data.get("revision"))
    except Attempt.DoesNotExist:
        raise Http404 from None
    except RevisionConflict:
        return private(JsonResponse({"error": "revision_conflict"}, status=409))
    except RequestDataTooBig:
        return private(JsonResponse({"error": "too_large"}, status=413))
    except (ValidationError, ValueError, TypeError):
        return private(JsonResponse({"error": "invalid_answers"}, status=400))
    return private(
        JsonResponse(
            {
                "revision": attempt.revision,
                "status": attempt.status,
                "server_now": timezone.now().isoformat(),
                "deadline": attempt.deadline.isoformat(),
            },
            status=200 if attempt.status == Attempt.Status.ACTIVE else 410,
        )
    )


@login_required(login_url="portal:login")
@require_http_methods(["GET"])
def result(request, attempt_id):
    require_sms(request)
    try:
        attempt = get_attempt(request.user, attempt_id)
    except Attempt.DoesNotExist:
        raise Http404 from None
    if attempt.status == Attempt.Status.ACTIVE:
        return redirect("exams:attempt", attempt_id=attempt.pk)
    return private(
        render(
            request,
            "exams/result.html",
            {"attempt": attempt, "course": attempt.exam.course, "exam": attempt.exam},
        )
    )
