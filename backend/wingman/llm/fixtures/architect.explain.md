The design separates **TaskController**, **TaskService** and **TaskRepository** (decision **DD-3**). The service holds the business rules, such as rejecting empty titles (**REQ-2**) and ordering by due date (**REQ-3**), so the Tester can check them without HTTP or a database.

**Alternative:** put the logic straight into the FastAPI route handlers. That means fewer classes and less code, but every test would then need an HTTP client and a database. For a product this small that is acceptable, but it makes REQ-2 and REQ-3 harder to test in isolation.

_(Mock answer: configure an LLM provider for real answers.)_
