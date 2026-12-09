import logging
from dataclasses import dataclass

from app.config import get_settings
from app.services import basic_auth, docker_ctl

# The image is built from provision/openrefine, it is not in a public registry
IMAGE_HINT = "Build it on the server:"


def image() -> str:
    """Image of the OpenRefine containers. The version is the setting OPENREFINE_VERSION."""

    return f"openrefine:{get_settings().openrefine_version}"


def build_command() -> str:
    """Builds the image that the app expects (OPENREFINE_VERSION, see versions.env)"""

    version = get_settings().openrefine_version
    return (
        f"docker build --build-arg OPENREFINE_VERSION={version} "
        f"-t openrefine:{version} provision/openrefine"
    )


logger = logging.getLogger(__name__)


@dataclass
class UserDataOpenRefine:
    userName: str
    password: str


def create_user_and_docker_or(user_data: UserDataOpenRefine, docker_port: int) -> bool:
    """Creates the OpenRefine container of a user and the basic auth login for it"""

    image = check_image()
    if not image.ok:
        logger.error("OpenRefine is not created: %s", image.text)
        return False
    if not create_docker_container(docker_port):
        # e.g. "Create again" while the old container still runs: the login is enough
        if not docker_ctl.is_running(
            docker_ctl.container_name("openrefine", docker_port)
        ):
            return False
        logger.warning("OpenRefine container was not created, but one runs: use it.")
    return basic_auth.set_basic_auth_user(
        user_data.userName, user_data.password, basic_auth.port_auth_file(docker_port)
    )


def check_image(ask_registry: bool = True) -> docker_ctl.ImageCheck:
    return docker_ctl.check_image(image(), ask_registry, IMAGE_HINT, build_command())


def create_docker_container(port: int) -> bool:
    if port is None:
        return False
    try:
        container = docker_ctl.run_container(
            image=image(),
            detach=True,
            name=docker_ctl.container_name("openrefine", port),
            ports=docker_ctl.published_ports("80/tcp", port),
            restart_policy={"Name": "unless-stopped", "MaximumRetryCount": 0},
        )
        logger.info("Created OpenRefine container: %s", container.short_id)
        return True
    except Exception as error:
        logger.error("Cannot create the OpenRefine container: %s", error)
        return False
