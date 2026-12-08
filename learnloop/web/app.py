from flask import Flask
import routes

app = Flask(__name__,
            static_folder='templates',
            template_folder='templates')

routes.add_routes(app)

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
