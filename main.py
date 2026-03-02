from datetime import date
from flask import Flask, render_template, redirect, url_for, request, jsonify
from flask_bootstrap import Bootstrap5
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import Integer, String, Date, DateTime, Enum
from datetime import datetime, timezone
import enum
from flask_wtf import FlaskForm
from wtforms.validators import DataRequired, URL
from wtforms import BooleanField, DateField, DateTimeField, SelectField, StringField, SubmitField, URLField
from dotenv import load_dotenv
import os
from flask_wtf.csrf import CSRFProtect




load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY']=os.getenv('SECRET_KEY')
app.config['DEBUG']=os.getenv('DEBUG')
Bootstrap5(app)
csrf = CSRFProtect(app)


class Base(DeclarativeBase):
    pass


class Priority(enum.Enum):
    LOW = 'low'
    MEDIUM = 'medium'
    HIGH = 'high'
    URGENT = 'urgent'

app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
db= SQLAlchemy(model_class=Base)
db.init_app(app)

#Configure DB table
class Tasks(db.Model):
    __tablename__ = 'tasks'
    
    id:Mapped[int] = mapped_column(Integer, primary_key=True)
    title:Mapped[str] = mapped_column(String(250), nullable=False, unique=True)
    description:Mapped[str] = mapped_column(String(500), nullable=False)
    status_id:Mapped[int] = mapped_column(Integer, db.ForeignKey('kanban_columns.id'), nullable=False)
    priority: Mapped[Priority] = mapped_column(Enum(Priority, native_enum=False), nullable=False)
    due_date:Mapped[date] = mapped_column(Date, nullable=False)
    sort_order:Mapped[int] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=True)
    
    # many-to-one: each task belongs to one column
    column:Mapped["Columns"] = relationship('Columns', back_populates="tasks")
    
    
class Columns(db.Model):
    __tablename__ = 'kanban_columns'
    id:Mapped[int] = mapped_column(Integer, primary_key=True)
    name:Mapped[str] = mapped_column(String(250), nullable=False)
    position:Mapped[int] = mapped_column(Integer, nullable=False)
    color:Mapped[str] = mapped_column(String(250), nullable=False)

    # One to many: a column can have many tasks
    tasks: Mapped[list['Tasks']] = relationship("Tasks", back_populates="column", cascade="all, delete-orphan", lazy='joined')
    
    
# Creating databases
with app.app_context():
    db.create_all()
    
    # Seed default columns if none exist
    if not Columns.query.first():
        default_columns = [
            Columns(name='Backlog',position=1, color='#adb5bd'),  # muted grey
            Columns(name='In Progress',position=2, color='#4361ee'),  # blue
            Columns(name='Blocked',position=3, color='#e63946'),  # soft red
            Columns(name='Review',position=4, color='#f4a261'),  # warm orange
            Columns(name='Done',position=5, color='#2a9d8f'),  # teal green
        ]
        db.session.add_all(default_columns)
        db.session.commit()
    

class TaskCard(FlaskForm):
    title = StringField('Title', validators=[DataRequired(message='Title is required')])
    description = StringField('Description', validators=[DataRequired(message='Description is required')])
    status = SelectField('Status', choices=[], coerce=int, validators=[DataRequired(message="Status is required")])
    priority = SelectField('Priority', choices=[(p.value,p.name.capitalize())for p in Priority], validators=[DataRequired()])
    due_date = DateField('due_date', validators=[DataRequired()])
    submit = SubmitField('submit')
    
print("DB URL:", os.getenv("DATABASE_URL"))

@app.route('/')
def home():
    form = TaskCard()
    sort = request.args.get('sort', 'default')
    # Get all columns and tasks within the columns
    columns = Columns.query.order_by((Columns.position).asc()).all()
    for column in columns:
        if sort == 'due_date':
            column.tasks.sort(key=lambda t: t.due_date)
        elif sort == 'priority':
            priority_order = {'urgent':0, 'high':1, 'medium':2, 'low':3}
            column.tasks.sort(key=lambda t: priority_order[t.priority.value])
    
    form.status.choices = [(c.id, c.name) for c in Columns.query.all()]
    return render_template('index.html', columns=columns, form=form, sort=sort, today=date.today())

@app.route('/add_task', methods=['GET', 'POST'])
def add_task():
    """Adding a Kanban Task Card"""
    form = TaskCard()
    form.status.choices = [(c.id, c.name) for c in Columns.query.all()]
    if form.validate_on_submit():
        new_task = Tasks(
        title = form.title.data,
        description = form.description.data, 
        status_id = form.status.data,
        priority = Priority(form.priority.data),
        due_date=form.due_date.data,
        )
        db.session.add(new_task)
        db.session.commit()
        return redirect(url_for('home'))
    return render_template('add_task.html', form=form)  

@app.route('/update_task', methods=['POST'])
def update_task():
    data = request.get_json()
    task_id = data.get('task_id')
    column_id = data.get('column_id')
    sort_order = data.get('sort_order')
    
    print(f"Updating task {task_id} to column {column_id}")  # add this
    
    if not task_id:
        return jsonify({'error': 'No task_id provided'}), 400
    
    task = db.session.get(Tasks, task_id)
    if not task:
        return jsonify({'error': 'Task not found'}), 404
        
    task.status_id = column_id
    task.sort_order = sort_order
    db.session.commit()
    return jsonify({'success': True})

csrf.exempt(update_task)
 
@app.route('/edit_task/<int:task_id>', methods=['GET','POST', "PATCH"])
def edit_task(task_id):
    task = db.session.get(Tasks, task_id)
    form = TaskCard(obj=task) # prepopulates form with the task data
    form.status.choices= [(c.id, c.name) for c in Columns.query.all()]
    
    if form.validate_on_submit():
        task.title = form.title.data
        task.description = form.description.data
        task.status_id = form.status.data
        task.priority = Priority(form.priority.data)
        task.due_date = form.due_date.data
        db.session.commit()
        return redirect(url_for('home'))
    
    return render_template('edit_task.html', form=form, task=task)
    
@app.route('/delete/<int:task_id>', methods=['GET','POST'])
def delete_task(task_id):
    task = db.session.get(Tasks, task_id)
    if not task:
        return jsonify({'error': 'Task not found'}), 404
    db.session.delete(task)
    db.session.commit()
    return redirect(url_for('home'))
                    

    
if __name__ == '__main__':
    app.run(debug='DEBUG')