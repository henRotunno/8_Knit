
# ================================================================================================
# 0) Imports
# ================================================================================================

from django.db.models import Q
from django.db.models import Count
from django.http import HttpResponse
import requests
import csv
from datetime import datetime

from django.urls import reverse_lazy
from django.utils import timezone
from django.contrib.auth.decorators import login_required

from django.contrib.auth.mixins import LoginRequiredMixin
from activities.models import Friends, Notifications, Recommendations, Activities, ActivityPerformance, Profile
from django.shortcuts import get_object_or_404, render, redirect
from django.views import View
from django.views.generic import ListView, TemplateView, UpdateView
from django.http import HttpResponse, JsonResponse
from django.template import loader

from .forms import ActivityPromptForm, ProfileForm
from .local_llm import (
    RecommendationUnavailable,
    recommend_activities,
    generate_local_response,
)
from .hybrid_pipeline import run_hybrid_pipeline

import time
from django.db.models import Avg, Min, Max

EXTERNAL_URL = "https://bored-api.appbrewery.com/filter"

VALID_TYPES = {
    "education",
    "recreational",
    "social",
    "diy",
    "charity",
    "cooking",
    "relaxation",
    "music",
    "busywork",
}
# ================================================================================================
# 1) Home page view
# ================================================================================================

def home(request):
   return render(request, 'home.html')

def local_llm_view(request):
    form = ActivityPromptForm(request.POST if request.method == "POST" else None)
    context = {"form": form}
    if request.method == "POST" and form.is_valid():
        try:
            context["response_text"], context["sources"] = recommend_activities(
                form.cleaned_data["prompt"]
            )
        except RecommendationUnavailable as exc:
            context["error"] = str(exc)

    return render(request, "local_llm.html", context)

# ================================================================================================
# 2) Friends_list view
# ================================================================================================


@login_required
def friends_list(request):
   friends = Friends.objects.all()
   q = ""




   if request.method == "POST":
       q = request.POST.get("q", "")


       if q:
           friends = Friends.objects.filter(Q(friend__username__icontains=q))
   return render(
   request,
   'friend_list.html',
   context={'Friends': friends, 'q': q, 'count': Friends.objects.count()}
   )
# view number 1 with render


# ================================================================================================
# 3) Notifications view
# ================================================================================================

@login_required
def notifications(request):
   notification = Notifications.objects.all()
   template = loader.get_template("notifications.html")
   context = {"notifications": notifications}
   output = template.render(context, request)
   return HttpResponse(output)\
# view number 2 with HttpResponse


# ================================================================================================
# 4) Recommendations View + External API handling
# ================================================================================================



class Recommendation(LoginRequiredMixin, ListView):
    model = Recommendations
    template_name = "recommendations.html"
    context_object_name = "recommendations"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Get all successful activity recommendation requests
        successful_records = ActivityPerformance.objects.filter(
            successful=True
        )

        # Calculate response time statistics
        performance = successful_records.aggregate(
            average=Avg("response_time_ms"),
            fastest=Min("response_time_ms"),
            slowest=Max("response_time_ms"),
        )

        # Count all requests
        total_requests = ActivityPerformance.objects.count()
        successful_requests = successful_records.count()

        # Calculate success rate
        success_rate = (
            round((successful_requests / total_requests) * 100, 2)
            if total_requests > 0 else 0
        )

        # Add performance statistics to the template
        context["system_performance"] = {
            "average_response": round(performance["average"], 2)
                if performance["average"] is not None else None,
            "fastest_response": round(performance["fastest"], 2)
                if performance["fastest"] is not None else None,
            "slowest_response": round(performance["slowest"], 2)
                if performance["slowest"] is not None else None,
            "total_requests": total_requests,
            "successful_requests": successful_requests,
            "success_rate": success_rate,
        }

        return context





# the API's price is a relative score: 0 is free, higher is more expensive

def price_label(p):
   if p is None:
       return "Unknown"
   if p == 0:
       return "Free"
   if p <= 0.2:
       return "$"
   if p <= 0.5:
       return "$$"
   return "$$$"



@login_required
def recommend_activity(request):
    # Start measuring recommendation processing time
    start_time = time.perf_counter()

    q = request.GET.get("q", "")
    if not q:
        return JsonResponse({"error": "Missing query parameter ?q="}, status=400)

    if q not in VALID_TYPES:
        return JsonResponse({
            "error": f"Unknown type '{q}'",
            "valid_types": sorted(VALID_TYPES)
        }, status=400)

    params = {"type": q}
    participants = request.GET.get("participants")

    if participants and participants.isdigit():
        params["participants"] = participants

    try:
        resp = requests.get(EXTERNAL_URL, params=params, timeout=5)

        if resp.status_code == 404:
            external = []
        else:
            resp.raise_for_status()
            external = resp.json()

    except requests.Timeout:
        # Record unsuccessful request timing
        elapsed_ms = (time.perf_counter() - start_time) * 1000

        ActivityPerformance.objects.create(
            response_time_ms=elapsed_ms,
            successful=False
        )

        return JsonResponse({"error": "External API timed out"}, status=504)

    except (requests.RequestException, ValueError):
        # Record unsuccessful request timing
        elapsed_ms = (time.perf_counter() - start_time) * 1000

        ActivityPerformance.objects.create(
            response_time_ms=elapsed_ms,
            successful=False
        )

        return JsonResponse({"error": "Could not fetch external data"}, status=502)

    if isinstance(external, dict):
        external = []

    internal_qs = Activities.objects.filter(category__iexact=q)
    internal_names = {a.activity_name.lower() for a in internal_qs}

    # Create live suggestions
    suggestions = []

    for item in external[:15]:
        text = item.get("activity", "")

        suggestions.append({
            "activity": text,
            "type": item.get("type"),
            "participants": item.get("participants"),
            "price": item.get("price"),
            "cost": price_label(item.get("price")),
            "accessibility": item.get("accessibility"),
            "already_in_our_app": any(
                n in text.lower() or text.lower() in n
                for n in internal_names
            ),
        })

    # Analytics
    prices = [
        s["price"] for s in suggestions
        if isinstance(s["price"], (int, float))
    ]

    accessibility_counts = {}

    for s in suggestions:
        label = s["accessibility"] or "Unknown"
        accessibility_counts[label] = accessibility_counts.get(label, 0) + 1

    analytics = {
        "avg_price": round(sum(prices) / len(prices), 2) if prices else None,
        "free_count": sum(1 for s in suggestions if s["cost"] == "Free"),
        "accessibility_counts": accessibility_counts,
        "overlap_with_internal": sum(
            s["already_in_our_app"] for s in suggestions
        ),
        "internal_category_counts": list(
            Activities.objects.values("category").annotate(
                total=Count("activity_id")
            )
        ),
    }

    # Prepare the response data
    response_data = {
        "query": q,
        "internal_matches": sorted(
            a.activity_name for a in internal_qs
        ),
        "analytics": analytics,
        "suggestions": suggestions,
    }

    # Calculate total processing time in milliseconds
    elapsed_ms = (time.perf_counter() - start_time) * 1000

    # Save successful request performance
    ActivityPerformance.objects.create(
        response_time_ms=elapsed_ms,
        successful=True
    )

    return JsonResponse(response_data)


@login_required
def activity_performance_stats(request):
    successful_records = ActivityPerformance.objects.filter(
        successful=True
    )

    performance = successful_records.aggregate(
        average=Avg("response_time_ms"),
        fastest=Min("response_time_ms"),
        slowest=Max("response_time_ms"),
    )

    total_requests = ActivityPerformance.objects.count()
    successful_requests = successful_records.count()

    success_rate = (
        round((successful_requests / total_requests) * 100, 2)
        if total_requests > 0 else 0
    )

    return JsonResponse({
        "average_response": round(performance["average"], 2)
            if performance["average"] is not None else None,
        "fastest_response": round(performance["fastest"], 2)
            if performance["fastest"] is not None else None,
        "slowest_response": round(performance["slowest"], 2)
            if performance["slowest"] is not None else None,
        "total_requests": total_requests,
        "successful_requests": successful_requests,
        "success_rate": success_rate,
    })


# ================================================================================================
# 5) Activities View
# ================================================================================================

class Hobbies(LoginRequiredMixin, View):


   def build_response(self, request, q):
       if q:
           activities = Activities.objects.filter(Q(activity_name__icontains=q))
       else:
           activities = Activities.objects.all()


       # Aggregations based on the filtered results
       total_activities = activities.count()
       activities_per_category = (
           activities
           .values('category')
           .annotate(total=Count('activity_id'))
           .order_by('-total')
       )


       return render(
           request,
           "activities.html",
           context={
               "Activities": activities,
               "q": q,
               "total_activities": total_activities,
               "totals": activities_per_category,
           }
       )


   def get(self, request):
       q = request.GET.get("q", "")
       return self.build_response(request, q)


   def post(self, request):
       q = request.POST.get("q") or request.GET.get("q") or ""
       return self.build_response(request, q)
# base
from django.views.generic import DetailView

# ================================================================================================
# 6) Detail views
# ================================================================================================

class ActivityDetail(LoginRequiredMixin, DetailView):
    model = Activities
    template_name = "activity_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["friendships"] = Friends.objects.filter(
            user_id__account=self.request.user
        ).select_related("friend")
        return context


class FriendDetail(LoginRequiredMixin, DetailView):
    model = Friends
    template_name = "friend_detail.html"
    context_object_name = "friendship"

    def get_queryset(self):
        return Friends.objects.filter(user_id__account=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        account = self.object.friend.account
        context["profile"] = Profile.objects.filter(user=account).first() if account else None
        return context

class ProfileView(LoginRequiredMixin, UpdateView):
    form_class = ProfileForm
    template_name = "profile.html"
    success_url = reverse_lazy("profile")

    def get_object(self, queryset=None):
        profile, _ = Profile.objects.get_or_create(user=self.request.user)
        return profile


class NotificationDetail(LoginRequiredMixin, DetailView):
   model = Notifications
   template_name = "notifcation_detail.html"


# ================================================================================================
# 7) Stats (Matplotlib)
# ================================================================================================


import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from django.db.models import Count
import io

@login_required
def stats_chart(request):
   category_counts = Activities.objects.values('category').annotate(total=Count('activity_id')).order_by('-total')


   labels = [c['category'] or "Uncategorized" for c in category_counts]
   counts = [c['total'] for c in category_counts]


   fig, ax = plt.subplots()
   ax.bar(labels, counts, color='#4C72B0')
   ax.set_title('Activities per Category')
   ax.set_ylabel('Count')
   plt.xticks(rotation=30, ha='right')
   fig.tight_layout()


   buf = io.BytesIO()
   fig.savefig(buf, format='png')
   plt.close(fig)
   buf.seek(0)


   return HttpResponse(buf.getvalue(), content_type='image/png')



@login_required
def stats(request):
   return render(request, 'stats.html')

@login_required
def activities_csv(request):
   activities = Activities.objects.all().order_by("activity_name")


   timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")


   response = HttpResponse(content_type="text/csv")
   response["Content-Disposition"] = (
       f'attachment; filename="activities_{timestamp}.csv"'
   )


   writer = csv.writer(response)


   writer.writerow(["activity_id", "activity_name", "category"])


   for activity in activities:
       writer.writerow([
           activity.activity_id,
           activity.activity_name,
           activity.category,
       ])


   return response

# ================================================================================================
# 7) JSON handling (activities)
# ================================================================================================


@login_required
def activities_json(request):
   activities = Activities.objects.all().order_by("activity_name")


   data = {
       "generated_at": timezone.now().isoformat(),
       "record_count": activities.count(),
       "activities": [
           {
               "activity_id": activity.activity_id,
               "activity_name": activity.activity_name,
               "category": activity.category,
           }
           for activity in activities
       ],
   }


   timestamp = timezone.now().strftime("%Y-%m-%d_%H-%M")


   response = JsonResponse(
       data,
       json_dumps_params={"indent": 2}
   )


   response["Content-Disposition"] = (
       f'attachment; filename="activities_{timestamp}.json"'
   )


   return response

@login_required
def reports(request):
   activities = Activities.objects.all().order_by("activity_name")


   # Summary 1: activities grouped by category
   category_summary = (
       Activities.objects
       .values("category")
       .annotate(total=Count("activity_id"))
       .order_by("-total")
   )


   # Summary 2: activities grouped by activity name
   activity_summary = (
       Activities.objects
       .values("activity_name")
       .annotate(total=Count("activity_id"))
       .order_by("-total")
   )


   return render(
       request,
       "reports.html",
       {
           "activities": activities,
           "category_summary": category_summary,
           "activity_summary": activity_summary,
           "total_activities": activities.count(),
       },
   )



# ================================================================================================
# 8) Login/Signup handling
# ================================================================================================

from django.contrib.auth import login
from .forms import CreateUser



def signup_view(request):
    """
    Show a sign-up form (GET),
    create an account (POST),
    then log the user in automatically.
    """
    if request.method == "POST":
        form = CreateUser(request.POST)
        if form.is_valid():
            # 1. Create the user in auth_user table
            new_user = form.save()

            # 2. Log them in immediately (no separate login step)
            login(
                request,
                new_user,
                backend="django.contrib.auth.backends.ModelBackend"
            )

            # 3. Send them somewhere in the app
            return redirect("home")
    else:
        form = CreateUser()

    return render(request, "signup.html", {"form": form})



@login_required
def redirect_root_view(request):
    return redirect("notifications")

# ================================================================================================
# 9) AI Hybrid Pipeline
# ================================================================================================

@login_required
def hybrid_ai_view(request):
    """
    Renders the hybrid AI UI on GET, and executes the pipeline on POST.
    Stage 1: Local Hugging Face model acts as a pre-filter/guardrail.
    Stage 2: External Groq cloud API generates refined text.
    """
    context = {}
    if request.method == "POST":
        from .hybrid_pipeline import run_hybrid_pipeline

        user_text = request.POST.get("user_text", "")
        result = run_hybrid_pipeline(user_text)
        context["result"] = result
        context["user_text"] = user_text

    return render(request, "hybrid_ai.html", context)


from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

@login_required
@require_POST
def toggle_favorite(request, pk):
    activity = get_object_or_404(Activities, pk=pk)
    if request.user in activity.favorited_by.all():
        activity.favorited_by.remove(request.user)
    else:
        activity.favorited_by.add(request.user)
    return redirect(request.META.get("HTTP_REFERER", "/"))

# ================================================================================================
# 10) Dashboard Widgets - System Performance (Server Status)
# ================================================================================================

import platform
import time
import psutil

SERVER_START_TIME = time.time()


@login_required
def server_status_api(request):
    cpu_percent = psutil.cpu_percent(interval=0.2)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    uptime_seconds = int(time.time() - SERVER_START_TIME)

    hours, remainder = divmod(uptime_seconds, 3600)
    minutes, _ = divmod(remainder, 60)

    data = {
        "status": "Healthy" if cpu_percent < 85 and memory.percent < 85 else "High Load",
        "uptime": f"{hours}h {minutes}m",
        "os": f"{platform.system()} ({platform.machine()})",
        "metrics": [
            {
                "resource": "CPU Usage",
                "used_percent": round(cpu_percent, 1),
                "detail": f"{cpu_percent}% across {psutil.cpu_count()} cores",
            },
            {
                "resource": "RAM Usage",
                "used_percent": round(memory.percent, 1),
                "detail": f"{round(memory.used / (1024**3), 2)} GB / {round(memory.total / (1024**3), 2)} GB",
            },
            {
                "resource": "Disk Space",
                "used_percent": round(disk.percent, 1),
                "detail": f"{round(disk.used / (1024**3), 1)} GB / {round(disk.total / (1024**3), 1)} GB",
            },
        ],
    }
    return JsonResponse(data)

# cyber metrics
from django.shortcuts import render
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
from .models import Cyber
from django.contrib.auth.decorators import user_passes_test
@user_passes_test(lambda user: user.is_superuser)

def security_dashboard(request):

    last_30_days = timezone.now() - timedelta(days=30)

    context = {
        'total_users': User.objects.count(),

        'active_users': User.objects.filter(
            is_active=True
        ).count(),

        'successful_logins': Cyber.objects.filter(
            event_type='LOGIN_SUCCESS',
            timestamp__gte=last_30_days
        ).count(),

        'failed_logins': Cyber.objects.filter(
            event_type='LOGIN_FAILURE',
            timestamp__gte=last_30_days
        ).count(),

        'recent_events': Cyber.objects.order_by(
            '-timestamp'
        )[:10],
    }

    return render(request, 'activities/security_dashboard.html', context)

