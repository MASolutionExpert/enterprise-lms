from django.contrib.staticfiles.handlers import StaticFilesHandler

from .wsgi import application as django_application

application = StaticFilesHandler(django_application)
