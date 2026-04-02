from flask import Flask, render_template, request, redirect, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import os

app = Flask(__name__)
app.secret_key = "library-secret-key-2024"

basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'test.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True)
    phone = db.Column(db.String(15))
    date_created = db.Column(db.DateTime, default=datetime.utcnow)

    borrows = db.relationship('Borrow', backref='user', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<User {self.id}>'


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    total_copies = db.Column(db.Integer, default=3)
    available_copies = db.Column(db.Integer, default=3)

    borrows = db.relationship('Borrow', backref='book', lazy=True)

    @property
    def available(self):
        return self.available_copies > 0


class Borrow(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey('book.id'), nullable=False)

    date_borrowed = db.Column(db.DateTime, default=datetime.utcnow)
    due_date = db.Column(db.DateTime)
    returned = db.Column(db.Boolean, default=False)


@app.route('/')
def index():
    users = User.query.all()
    books = Book.query.all()
    borrows = Borrow.query.filter_by(returned=False).all()

    categories = {}
    for book in books:
        categories.setdefault(book.category, []).append(book)

    # Count active borrows per user for limit display
    borrow_counts = {u.id: Borrow.query.filter_by(user_id=u.id, returned=False).count()
                     for u in users}

    return render_template(
        'index.html',
        users=users,
        books=books,
        borrows=borrows,
        categories=categories,
        borrow_counts=borrow_counts,
        now=datetime.utcnow()
    )


@app.route('/add', methods=['POST'])
def add_user():
    name = request.form['name']
    email = request.form['email']
    phone = request.form['phone']
    book_id = request.form.get('book_id')

    new_user = User(name=name, email=email, phone=phone)

    try:
        db.session.add(new_user)
        db.session.flush()

        if book_id:
            book = Book.query.get(int(book_id))
            if book and book.available_copies > 0:
                borrow_rec = Borrow(
                    user_id=new_user.id,
                    book_id=book.id,
                    due_date=datetime.utcnow() + timedelta(days=7)
                )
                book.available_copies -= 1
                db.session.add(borrow_rec)
            elif book and book.available_copies <= 0:
                flash(f"No copies of \"{book.title}\" available.", "error")

        db.session.commit()
        return redirect('/')
    except Exception as e:
        db.session.rollback()
        return f"Error adding user: {e}"


@app.route('/delete/<int:id>')
def delete(id):
    user = User.query.get_or_404(id)

    try:
        # Restore copies for any books not yet returned
        for borrow in user.borrows:
            if not borrow.returned:
                borrow.book.available_copies += 1
        # cascade='all, delete-orphan' on the relationship will
        # automatically delete all borrow records when the user is deleted
        db.session.delete(user)
        db.session.commit()
        return redirect('/')
    except Exception as e:
        db.session.rollback()
        return f"Error deleting user: {e}"


@app.route('/update/<int:id>', methods=['GET', 'POST'])
def update(id):
    user = User.query.get_or_404(id)

    if request.method == 'POST':
        user.name = request.form['name']
        user.email = request.form['email']
        user.phone = request.form['phone']

        try:
            db.session.commit()
            return redirect('/')
        except Exception as e:
            return f"Error updating user: {e}"

    return render_template('update.html', user=user)


@app.route('/borrow/<int:user_id>', methods=['POST'])
@app.route('/borrow/<int:user_id>/<int:book_id>', methods=['GET'])
def borrow(user_id, book_id=None):
    # POST: book_id comes from form (student table borrow button)
    # GET:  book_id comes from the URL (backwards compatibility)
    if book_id is None:
        book_id = request.form.get('book_id', type=int)

    if not book_id:
        flash("No book was selected.", "error")
        return redirect('/')

    user = User.query.get_or_404(user_id)
    book = Book.query.get_or_404(book_id)

    # Check: no copies left
    if book.available_copies <= 0:
        flash(f"No copies of \"{book.title}\" are currently available.", "error")
        return redirect('/')

    # Check: student already has this exact book (not yet returned)
    already_borrowed = Borrow.query.filter_by(
        user_id=user_id, book_id=book_id, returned=False
    ).first()
    if already_borrowed:
        flash(f"{user.name} has already borrowed \"{book.title}\" and hasn't returned it yet.", "error")
        return redirect('/')

    # Check: student is at the 6-book limit
    active_count = Borrow.query.filter_by(user_id=user_id, returned=False).count()
    if active_count >= 6:
        flash(f"{user.name} has reached the 6-book borrowing limit. A book must be returned first.", "error")
        return redirect('/')

    record = Borrow(
        user_id=user_id,
        book_id=book_id,
        due_date=datetime.utcnow() + timedelta(days=7)
    )

    book.available_copies -= 1
    db.session.add(record)
    db.session.commit()

    return redirect('/')


@app.route('/return/<int:borrow_id>')
def return_book(borrow_id):
    record = Borrow.query.get_or_404(borrow_id)

    record.returned = True
    record.book.available_copies += 1

    db.session.commit()

    return redirect('/')


if __name__ == "__main__":
    with app.app_context():
        # Drop and recreate tables if schema has changed (e.g. new columns added).
        # Remove these two lines once your database is stable.
        db.drop_all()
        db.create_all()

        if Book.query.count() == 0:
            book_list = [
                ("Primary Maths", "Mathematics"),
                ("Understanding Maths", "Mathematics"),
                ("Primary English", "English"),
                ("English Aid", "English"),
                ("Kiswahili Kitukuzwe", "Kiswahili"),
                ("Kiswahili kwa Darasa", "Kiswahili"),
                ("Primary Science", "Science"),
                ("Golden Tips Science", "Science"),
                ("Primary SST", "Social Studies"),
                ("Our Lives Today SST", "Social Studies"),
                ("Primary CRE", "CRE"),
                ("Spotlight CRE", "CRE"),
            ]

            books = [Book(title=t, category=c, total_copies=3, available_copies=3)
                     for t, c in book_list]

            db.session.add_all(books)
            db.session.commit()

    app.run(debug=True)
