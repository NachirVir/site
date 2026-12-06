import os
import random

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import (LoginManager, UserMixin, login_required, login_user,
                         logout_user)

from models import Question, StudentAnswer, db

load_dotenv()


def get_required_env(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Не задана переменная окружения {name}. "
            "Скопируйте .env.example в .env и заполните его (см. README)."
        )
    return value


app = Flask(__name__)
app.config['SECRET_KEY'] = get_required_env('SECRET_KEY')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

# Учитель в системе один: логин и пароль берутся из .env
TEACHER_USERNAME = get_required_env('TEACHER_USERNAME')
TEACHER_PASSWORD = get_required_env('TEACHER_PASSWORD')

login_manager = LoginManager(app)
login_manager.login_view = 'login'

with app.app_context():
    db.create_all()  # Создание базы данных


class User(UserMixin):
    def __init__(self, id):
        self.id = id


@login_manager.user_loader
def load_user(user_id):
    if user_id == TEACHER_USERNAME:
        return User(user_id)
    return None


@app.route('/', methods=['GET'])
def index():
    topics = db.session.query(Question.topic).distinct().all()
    topics = [topic[0] for topic in topics]
    return render_template('index.html', topics=topics)

@app.route('/quiz', methods=['POST'])
def quiz():
    selected_topic = request.form.get('topic')
    if selected_topic:
        # Получаем все вопросы по выбранной теме
        all_questions = Question.query.filter_by(topic=selected_topic).all()

        # Проверяем, достаточно ли вопросов для теста
        if len(all_questions) < 10:
            flash(f"Для темы '{selected_topic}' недостаточно вопросов (нужно минимум 10).", "danger")
            return redirect(url_for('index'))

        # Выбираем 10 случайных вопросов без повторов
        try:
            questions = random.sample(all_questions, 10)
        except ValueError:
            flash(f"Для темы '{selected_topic}' недостаточно вопросов для составления теста без повторов.", "danger")
            return redirect(url_for('index'))


        return render_template('quiz.html', questions=questions, topic=selected_topic)
    else:
        flash("Выберите тему!", "danger")
        return redirect(url_for('index'))

@app.route('/submit_answers', methods=['POST'])
def submit_answers():
    student_name = request.form.get('name', '').strip()
    student_class = request.form.get('class', '').strip()
    question_ids = request.form.getlist('question_ids[]')
    answers = request.form.getlist('answers[]')

    if not student_name or not student_class:
        flash("Ошибка: Фамилия и класс обязательны для заполнения!", "danger")
        return redirect(url_for('index'))

    if len(question_ids) != len(answers):
        flash("Ошибка: Количество ответов не соответствует количеству вопросов", "danger")
        return redirect(url_for('index'))

    # Проверка правильности ответов и запись в базу данных
    for i in range(len(question_ids)):
        question_id = question_ids[i]
        student_answer_text = answers[i].strip().lower() # очистка от пробелов и приведение к нижнему регистру
        try:
            question = Question.query.get(question_id)
            if question:
                is_correct = student_answer_text == question.correct_answer.lower()
                student_answer = StudentAnswer(student_name=student_name, student_class=student_class, question_id=question_id, student_answer=answers[i], is_correct=is_correct)
                db.session.add(student_answer)
            else:
                flash(f"Ошибка: Вопрос с ID {question_id} не найден.", "danger") # сообщение об ошибке, если вопрос не найден
                return redirect(url_for('index'))

        except Exception as e:
            flash(f"Ошибка при сохранении ответа: {str(e)}", "danger")
            db.session.rollback()
            return redirect(url_for('index'))


    try:
        db.session.commit()
        flash('Ответы успешно сохранены', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Ошибка сохранения ответов: {str(e)}', 'danger')

    return redirect(url_for('index'))

@app.route('/add_questions', methods=['GET', 'POST'])
@login_required
def add_questions():
    if request.method == 'POST':
        try:
            topic = request.form.get('topic', '').strip()
            question_text = request.form.get('question_text', '').strip()
            correct_answer = request.form.get('correct_answer', '').strip() # Добавлено получение правильного ответа

            if not topic or not question_text or not correct_answer: # проверка на все поля
                raise ValueError("Все поля (Тема, Вопрос, Правильный ответ) обязательны для заполнения.")

            question = Question(topic=topic, question_text=question_text, correct_answer=correct_answer) # Добавлено correct_answer
            db.session.add(question)
            db.session.commit()
            flash('Вопрос успешно добавлен!', 'success')
        except KeyError as e:
            flash(f"Отсутствует поле: {str(e)}", "danger")
        except ValueError as e:
            flash(str(e), "danger")
        except Exception as e:
            app.logger.error("Ошибка добавления вопроса: %s", e)
            flash(f'Ошибка добавления вопроса: {str(e)}', 'danger')
        return redirect(url_for('add_questions'))
    return render_template('add_questions.html')

@app.route('/teacher', methods=['GET', 'POST'])
@login_required
def teacher():
    classes = db.session.query(StudentAnswer.student_class).distinct().all()
    classes = [cls.student_class for cls in classes]

    students = None
    selected_class = None
    error_message = None

    if request.method == 'POST':
        if 'clear_answers' in request.form:
            selected_class = request.form.get('class')
            if selected_class:
                try:
                    rows_deleted = StudentAnswer.query.filter_by(student_class=selected_class).delete()
                    db.session.commit()
                    flash(f"Удалено {rows_deleted} ответов класса '{selected_class}'.", "success")
                except Exception as e:
                    db.session.rollback()
                    error_message = f"Ошибка при удалении данных: {type(e).__name__}: {e}"
                    app.logger.error(error_message)
            else:
                error_message = "Выберите класс для очистки!"
        else:
            selected_class = request.form.get('class')
            if selected_class:
                try:
                    students = db.session.query(StudentAnswer.student_name).filter_by(student_class=selected_class).distinct().all()
                    students = [student.student_name for student in students]
                except Exception as e:
                    error_message = f"Ошибка при получении данных: {type(e).__name__}: {e}"
                    db.session.rollback()
                    app.logger.error(error_message)
            else:
                error_message = "Выберите класс!"

    return render_template('teacher.html', classes=classes, students=students, selected_class=selected_class, error_message=error_message) # передаем error_message в шаблон

@app.route('/teacher/clear_answers', methods=['POST'])
@login_required
def teacher_clear_answers():
    class_name = request.form.get('class_name')
    if class_name:
        try:
            rows_deleted = StudentAnswer.query.filter_by(student_class=class_name).delete()
            db.session.commit()
            flash(f"Удалено {rows_deleted} ответов класса '{class_name}'.", "success")
            return redirect(url_for('teacher'))
        except Exception as e:
            flash(f"Ошибка при удалении ответов: {type(e).__name__}: {e}", "error")
            app.logger.error("Ошибка очистки ответов: %s", e)
            return redirect(url_for('teacher')) #Перенаправление для перезагрузки страницы
    else:
        flash("Выберите класс для очистки!", "error")
        return redirect(url_for('teacher'))

@app.route('/delete_question', methods=['GET', 'POST'])
@login_required
def delete_question():
    if request.method == 'POST':
        question_text = request.form.get('question_text')
        question = Question.query.filter_by(question_text=question_text).first()
        if question:
            # Удалить ответы на вопрос
            StudentAnswer.query.filter_by(question_id=question.id).delete()
            # Удалить вопрос
            db.session.delete(question)
            db.session.commit()
            flash('Вопрос успешно удален', 'success')
        else:
            flash('Вопрос не найден', 'error')
        return redirect(url_for('delete_question'))
    return render_template('delete_question.html')

@app.route('/student_details/<student_name>/<student_class>')
@login_required
def student_details(student_name, student_class):
    student_answers_with_questions = db.session.query(Question, StudentAnswer).join(StudentAnswer, Question.id == StudentAnswer.question_id).filter(StudentAnswer.student_name == student_name, StudentAnswer.student_class == student_class).all()

    return render_template('student_details.html', student_answers_with_questions=student_answers_with_questions, student_name=student_name, student_class=student_class)
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        if username == TEACHER_USERNAME and password == TEACHER_PASSWORD:
            user = User(username)
            login_user(user)
            return redirect(url_for('teacher'))
        else:
            flash('Invalid credentials', 'danger')

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000,debug=False)
