from django import forms

from apps.forums.templatetags.forum_tags import sanitize
from apps.gallery.forms import CommentForm as GalleryCommentForm

from .models import Comment

MAX_UPLOAD_MB = 100


class SubmitForm(forms.Form):
    title = forms.CharField(max_length=255)
    version = forms.CharField(max_length=50, required=False)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 6}), required=False)
    upload = forms.FileField(help_text=f"Up to {MAX_UPLOAD_MB} MB.")
    screenshot = forms.ImageField(required=False, help_text="Optional.")

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f"Files can be up to {MAX_UPLOAD_MB} MB.")
        return upload

    def clean_description(self):
        return sanitize(self.cleaned_data["description"])


class CommentForm(GalleryCommentForm):
    class Meta(GalleryCommentForm.Meta):
        model = Comment
