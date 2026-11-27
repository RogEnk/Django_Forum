from django.shortcuts import get_object_or_404, redirect, render

from .models import Page


def home(request):
    page = Page.objects.filter(is_home=True).first()
    if page is None:
        # No welcome page yet: go straight to the forum.
        return redirect("forums:index")
    return render(request, "pages/page.html", {"page": page})


def page(request, slug):
    page = get_object_or_404(Page, slug=slug)
    if page.is_home:
        return redirect("pages:home")
    return render(request, "pages/page.html", {"page": page})
