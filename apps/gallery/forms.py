from django import forms
from django.core.validators import FileExtensionValidator

from apps.forums.templatetags.forum_tags import sanitize

from .models import Album, Comment

MAX_UPLOAD_MB = 15


class UploadForm(forms.Form):
    image = forms.ImageField(
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "gif", "webp"])],
        help_text=f"JPEG, PNG, GIF or WebP, up to {MAX_UPLOAD_MB} MB.",
    )
    title = forms.CharField(max_length=255)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)
    album = forms.ModelChoiceField(queryset=Album.objects.none(), required=False,
                                   help_text="Optional. Leave empty to add it to the category only.")

    def __init__(self, *args, albums=None, **kwargs):
        super().__init__(*args, **kwargs)
        if albums is not None:
            self.fields["album"].queryset = albums

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image.size > MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f"Images can be up to {MAX_UPLOAD_MB} MB.")
        return image

    def clean_description(self):
        return sanitize(self.cleaned_data["description"])


class AlbumForm(forms.ModelForm):
    class Meta:
        model = Album
        fields = ("name", "description", "visibility")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_description(self):
        return sanitize(self.cleaned_data["description"])


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("content",)
        labels = {"content": "Comment"}
        widgets = {"content": forms.Textarea(attrs={"rows": 3})}

    def clean_content(self):
        from django.utils.html import strip_tags

        html = sanitize(self.cleaned_data["content"])
        if not strip_tags(html).strip():
            raise forms.ValidationError("Please write a comment.")
        return html
