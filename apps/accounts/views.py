from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.origin import check_trusted_origin
from apps.core.permissions import IsAdmin
from apps.core.serializers import ErrorSerializer

from . import services
from .authentication import clear_session_cookie, set_session_cookie
from .models import User
from .serializers import (
    AccessSerializer,
    LoginRequestSerializer,
    LoginResponseSerializer,
    PasswordSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)

ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Validation or business-rule error"),
    401: OpenApiResponse(ErrorSerializer, description="Missing, invalid or expired token"),
    403: OpenApiResponse(ErrorSerializer, description="Authenticated but not allowed"),
}


# --------------------------------------------------------------------------
# Auth
# --------------------------------------------------------------------------


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Auth"],
        summary="Sign in (sets the HttpOnly session cookie)",
        auth=[],
        request=LoginRequestSerializer,
        responses={200: LoginResponseSerializer, 400: ERRORS[400], 403: ERRORS[403]},
    )
    def post(self, request):
        if request.META.get("HTTP_ORIGIN") or request.META.get("HTTP_REFERER"):
            # Browser request: block login CSRF from untrusted sites.
            check_trusted_origin(request)
        body = LoginRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        user, token, raw = services.login(**body.validated_data)
        response = Response({"expiresAt": token.expires_at, "user": UserSerializer(user).data})
        set_session_cookie(response, raw, token.expires_at)
        return response


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Auth"], summary="Sign out (revokes the session, clears the cookie)",
                   request=None, responses={204: None, 401: ERRORS[401]})
    def post(self, request):
        services.logout(user=request.user, token=request.auth)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_session_cookie(response)
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Auth"], summary="Current user", responses={200: UserSerializer, 401: ERRORS[401]})
    def get(self, request):
        return Response(UserSerializer(request.user).data)


# --------------------------------------------------------------------------
# User administration (admin only)
# --------------------------------------------------------------------------


class UserListCreateView(APIView):
    permission_classes = [IsAdmin]

    @extend_schema(tags=["Users"], summary="List users", responses={200: UserSerializer(many=True), **ERRORS})
    def get(self, request):
        users = User.objects.order_by("-is_active", "full_name")
        return Response(UserSerializer(users, many=True).data)

    @extend_schema(
        tags=["Users"],
        summary="Create user",
        request=UserCreateSerializer,
        responses={201: UserSerializer, 409: OpenApiResponse(ErrorSerializer, description="Username taken"), **ERRORS},
    )
    def post(self, request):
        body = UserCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        user = services.create_user(
            actor=request.user,
            username=data["username"],
            full_name=data["fullName"],
            role=data["role"],
            password=data["password"],
        )
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAdmin]

    @extend_schema(tags=["Users"], summary="Get user", responses={200: UserSerializer, 404: ERRORS[400], **ERRORS})
    def get(self, request, user_id: int):
        return Response(UserSerializer(services.get_user(user_id)).data)

    @extend_schema(
        tags=["Users"],
        summary="Update name / role",
        request=UserUpdateSerializer,
        responses={200: UserSerializer, **ERRORS},
    )
    def patch(self, request, user_id: int):
        body = UserUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        user = services.update_user(
            actor=request.user,
            user_id=user_id,
            full_name=data.get("fullName"),
            role=data.get("role"),
        )
        return Response(UserSerializer(user).data)


class UserPasswordView(APIView):
    permission_classes = [IsAdmin]

    @extend_schema(
        tags=["Users"],
        summary="Set / reset password (signs the user out everywhere)",
        request=PasswordSerializer,
        responses={204: None, **ERRORS},
    )
    def post(self, request, user_id: int):
        body = PasswordSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        services.set_password(
            actor=request.user,
            user_id=user_id,
            password=body.validated_data["password"],
            current_token=request.auth,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserAccessView(APIView):
    permission_classes = [IsAdmin]

    @extend_schema(
        tags=["Users"],
        summary="Remove or restore access",
        request=AccessSerializer,
        responses={200: UserSerializer, **ERRORS},
    )
    def post(self, request, user_id: int):
        body = AccessSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        user = services.set_access(actor=request.user, user_id=user_id, is_active=body.validated_data["isActive"])
        return Response(UserSerializer(user).data)
