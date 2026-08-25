from flask import Flask, render_template_string

app = Flask(__name__)

@app.route("/")
def home():
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>Flask HTML Response</title>
        <style>
            body { font-family: Arial, sans-serif; text-align: center; margin-top: 50px; background-color: #f4f4f9; }
            .card { display: inline-block; padding: 20px 40px; background: white; border-radius: 8px; box-shadow: 0 4px 8px rgba(0,0,0,0.1); }
            h1 { color: #333; }
            p { color: #666; }
        </style>
    </head>
    <body>
        <div class="card">
            <h1>Hello from Flask!</h1>
            <p>This HTML page was returned directly from an API endpoint.</p>
        </div>
    </body>
    </html>
    """
    return render_template_string(html_content)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)