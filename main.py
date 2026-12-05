from backend import SystemController
from frontend import DashboardUI


def main() -> None:
    controller = SystemController()
    app = DashboardUI(controller)
    app.mainloop()


if __name__ == "__main__":
    main()
