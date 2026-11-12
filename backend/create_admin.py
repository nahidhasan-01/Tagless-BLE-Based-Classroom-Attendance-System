"""Create the first administrator without changing existing account roles."""
import argparse
import getpass
import re
from auth import hash_password
from db import database_path, open_database
from admin import initialize_admin

def create_first_admin(path, university_id, full_name, password):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', university_id):
        raise ValueError('Use 1–64 letters, digits, underscores or hyphens for the ID.')
    if not full_name.strip() or len(full_name.strip()) > 150:
        raise ValueError('Enter a name of 1–150 characters.')
    encoded = hash_password(password)
    initialize_admin(path)
    with open_database(path, write=True) as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM users WHERE role='ADMIN' AND is_active=1").fetchone():
            raise ValueError('An active administrator already exists. Use the admin panel to create additional accounts.')
        if c.execute('SELECT 1 FROM users WHERE university_id=?', (university_id,)).fetchone():
            raise ValueError('That ID already exists. Choose a separate administrator ID.')
        identifier = c.execute("INSERT INTO users(university_id,full_name,role,is_active,password_hash) VALUES(?,?,'ADMIN',1,?)", (university_id, full_name.strip(), encoded)).lastrowid
        c.execute("INSERT INTO admin_audit(actor_id,action,resource,resource_id,changes) VALUES(?,'BOOTSTRAP','users',?,'{}')", (identifier, identifier))

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database')
    args=parser.parse_args()
    try:
        identifier=input('New administrator ID: ').strip()
        name=input('Full name: ').strip()
        password=getpass.getpass('Password (12–128 characters): ')
        if password != getpass.getpass('Confirm password: '):
            raise ValueError('Passwords do not match.')
        create_first_admin(database_path(args.database), identifier, name, password)
        print('Administrator created. Open http://localhost:3000/admin and sign in.')
    except (ValueError, EOFError, KeyboardInterrupt) as error:
        print(str(error) or 'Cancelled.')
        raise SystemExit(1)
