# Civic Connect

Civic Connect is a Django-based civic issue reporting and management platform.

Users cacn log in and report civic issues that needs resolving. There is an upvote system that can determine the intensity of the issue and a user can see the status of their reported issue on their dashboard.

## Setup

### 1. Create and activate the virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env`, generate a strong `SECRET_KEY`, and set the MySQL credentials.
The initial local `.env` uses SQLite so Phase 1 can be verified before MySQL is available.

For MySQL, set `USE_SQLITE=False` and provide the `MYSQL_*` values.
Create the database and user before migrations, for example:

```sql
CREATE DATABASE civic_connect CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'civic_connect'@'localhost' IDENTIFIED BY 'change-me';
GRANT ALL PRIVILEGES ON civic_connect.* TO 'civic_connect'@'localhost';
FLUSH PRIVILEGES;
```

### 4. Validate, migrate, and start

```bash
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/` and `http://127.0.0.1:8000/admin/`.
Before submitting a report, use Django admin to create an active jurisdiction.
Citizens can register through the public registration page.

The database foundation includes custom users, jurisdictions, departments,
category-based department routing, issues, issue images, assignments, status
history, comments, and votes.

The homepage uses Django templates with Bootstrap 5 and displays report
statistics and recent issues from the database. Citizens can register, sign in,
submit issue reports with at least one photograph, manage their profile, view public issue
details, add comments, and upvote a report while signed in. Upvote counts provide
a community-impact signal alongside the reporter-selected severity.

The public map is available at `/map/`. It uses Leaflet and OpenStreetMap,
supports category/status/search filters and browser geolocation, and provides
a location-selection mode. Its GeoJSON endpoint returns public map fields only;
reporter details are never included.

Configure one category-to-department route for each category and jurisdiction in
Django admin under **Department routings**. A new report with an active matching
route is assigned directly to that department. Reports without a configured
active route remain in the manual assignment queue.

Administrators can see the full report register at `/manage/assignments/`, filter
it independently by jurisdiction and department, and inspect each report's
department and upvote count. They can also review and assign reports that need
manual routing. Officials can set an assigned report to any status using the
vertically stacked status buttons on their dashboard. Each status change is
recorded in the report timeline and creates an in-app notification for the
reporting citizen, available from their account page.
