"""Запускає всі три завдання лабораторної роботи № 1."""

from labs.lab01 import task1, task2, task3


def main():
    print("=== Завдання 1: надійність паролів ===")
    task1.main()

    print("\n=== Завдання 2: контроль доступу ===")
    task2.main()

    print("\n=== Завдання 3: хешування і журнал ===")
    task3.main()


if __name__ == "__main__":
    main()
