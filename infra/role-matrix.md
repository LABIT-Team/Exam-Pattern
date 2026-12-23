# Role-Based Access Control Matrix

| Role | Intended Access |
|------|-----------------|
| Student | View and take assigned exams |
| Tutor | Access permitted tutoring features |
| Instructor | Create and manage exams |
| Admin | Manage users and system configuration |

## Security Rules
- Students must not perform instructor actions.
- Tutors must not receive administrative permissions.
- Instructors must not receive unrestricted admin access.
- Admin permissions must be restricted to authorized users.

## Status
Draft - Pending confirmation from Roles 2-4.

## Notes
Final permissions must be agreed upon with the
backend and application team before implementation.
