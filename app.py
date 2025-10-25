import sqlite3, threading, smtplib, datetime, requests, json, os
from dotenv import load_dotenv
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk, scrolledtext
from apscheduler.schedulers.background import BackgroundScheduler

load_dotenv()

DB = "business.db"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_USER = os.getenv('SMTP_USER', 'your.email@gmail.com')
SMTP_PASS = os.getenv('SMTP_PASS', 'your_app_password')
DAILY_SUMMARY_HOUR = 18
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', '12345')

GROQ_API_KEY = os.getenv('GROQ_API_KEY', 'your_groq_api_key_here')
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
AI_ENABLED = True

def init_db():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    cur.execute("""CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT, email TEXT, phone TEXT)""")

    cur.execute("""CREATE TABLE IF NOT EXISTS invoices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER,
                    amount REAL,
                    description TEXT,
                    created_at TEXT,
                    sent INTEGER DEFAULT 0,
                    FOREIGN KEY(client_id) REFERENCES clients(id))""")

    existing_columns = [info[1] for info in cur.execute("PRAGMA table_info(invoices)").fetchall()]
    new_columns = [
        ("due_date", "TEXT"),
        ("payment_method", "TEXT"),
        ("project_name", "TEXT"),
        ("notes", "TEXT")
    ]
    for column_name, column_type in new_columns:
        if column_name not in existing_columns:
            cur.execute(f"ALTER TABLE invoices ADD COLUMN {column_name} {column_type}")

    conn.commit()
    conn.close()

def add_client(name, email, phone):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("INSERT INTO clients (name, email, phone) VALUES (?, ?, ?)", (name, email, phone))
    conn.commit()
    conn.close()

def list_clients(search_term=""):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    query = "SELECT id, name, email, phone FROM clients WHERE name LIKE ? OR email LIKE ? ORDER BY id DESC"
    cur.execute(query, (f"%{search_term}%", f"%{search_term}%"))
    rows = cur.fetchall()
    conn.close()
    return rows

def get_client_by_id(client_id):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT id, name, email, phone FROM clients WHERE id = ?", (client_id,))
    row = cur.fetchone()
    conn.close()
    return row

def add_invoice(client_id, amount, desc, due_date, payment_method, project_name, notes):
    now = datetime.datetime.now().isoformat()
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("""INSERT INTO invoices (client_id, amount, description, created_at, due_date, payment_method, project_name, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (client_id, amount, desc, now, due_date, payment_method, project_name, notes))
    conn.commit()
    conn.close()

def list_invoices():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("""SELECT invoices.id, clients.name, clients.email, invoices.amount, invoices.description,
                          invoices.created_at, invoices.sent, invoices.due_date, invoices.payment_method,
                          invoices.project_name, invoices.notes
                   FROM invoices JOIN clients ON invoices.client_id = clients.id
                   ORDER BY invoices.id DESC""")
    rows = cur.fetchall()
    conn.close()
    return rows

def mark_invoice_sent(invoice_id):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("UPDATE invoices SET sent = 1 WHERE id = ?", (invoice_id,))
    conn.commit()
    conn.close()

def get_unsent_invoices():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("""SELECT invoices.id, clients.name, clients.email, invoices.amount,
                          invoices.description, invoices.due_date, invoices.payment_method,
                          invoices.project_name, invoices.notes
                   FROM invoices
                   JOIN clients ON invoices.client_id = clients.id
                   WHERE invoices.sent = 0
                   ORDER BY invoices.id DESC""")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_all_clients_with_invoices():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("""SELECT DISTINCT clients.id, clients.name, clients.email, clients.phone
                   FROM clients
                   JOIN invoices ON clients.id = invoices.client_id
                   ORDER BY clients.name""")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_groq_ai_response(prompt, max_tokens=500):
    if not AI_ENABLED or not GROQ_API_KEY:
        return "AI features disabled. Please check API configuration."

    try:
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        }

        data = {
            "messages": [{"role": "user", "content": prompt}],
            "model": "llama-3.1-8b-instant",
            "temperature": 0.7,
            "max_tokens": max_tokens,
            "top_p": 1,
            "stream": False
        }

        response = requests.post(
            GROQ_API_URL,
            headers=headers,
            json=data,
            timeout=10
        )

        if response.status_code == 200:
            result = response.json()
            return result["choices"][0]["message"]["content"].strip()
        else:
            return f"AI Error: {response.status_code} - {response.text}"

    except Exception as e:
        return f"AI Connection Failed: {str(e)}"

def generate_invoice_description_ai(project_name, amount, client_name=""):
    prompt = f"""You are a business assistant. Create professional invoice descriptions.

Project: {project_name}
Amount: ${amount}
Client: {client_name}

Generate 3 different professional invoice descriptions. Make them clear, concise and business-appropriate.

Format as:
1. [Description 1]
2. [Description 2]
3. [Description 3]"""

    return get_groq_ai_response(prompt)

def generate_payment_reminder_ai(client_name, invoice_id, amount, days_overdue=0):
    prompt = f"""Write a professional but friendly payment reminder email for a business.

Client Name: {client_name}
Invoice Number: #{invoice_id}
Amount Due: ${amount}
Days Overdue: {days_overdue}

Write a polite payment reminder that maintains good client relationship while ensuring payment collection. Be professional but not too aggressive."""

    return get_groq_ai_response(prompt)

def generate_business_insights_ai(invoices_data):
    prompt = f"""Analyze this business invoice data and provide actionable insights:

{invoices_data}

Provide 3 key business insights and 2 practical recommendations for growth. Be specific and data-driven."""

    return get_groq_ai_response(prompt, max_tokens=800)

def generate_client_email_ai(client_name, purpose, tone="professional"):
    prompt = f"""Write a {tone} business email to client: {client_name}

Purpose: {purpose}

Write a complete email with subject line and body. Make it appropriate for business communication."""

    return get_groq_ai_response(prompt)

def smart_invoice_recommendations_ai(client_history, current_project):
    prompt = f"""Based on this client's history and current project, provide invoice recommendations:

Client History:
{client_history}

Current Project: {current_project}

Suggest appropriate pricing, description, and payment terms. Provide 2-3 specific recommendations."""

    return get_groq_ai_response(prompt)

def send_email(to_email, subject, body, background=True):
    def _send():
        try:
            msg = MIMEMultipart()
            msg['From'] = SMTP_USER
            msg['To'] = to_email
            msg['Subject'] = subject
            msg.attach(MIMEText(body, 'plain'))
            s = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
            s.starttls()
            s.login(SMTP_USER, SMTP_PASS)
            s.send_message(msg)
            s.quit()
            print(f"Email sent to {to_email}")
        except Exception as e:
            print(f"Email error: {e}")
    if background:
        threading.Thread(target=_send, daemon=True).start()
    else:
        _send()

def send_invoice_email(invoice_id, client_email, client_name, amount, description, due_date, payment_method, project_name, notes):
    subject = f"Invoice #{invoice_id} from Your Business"
    body = f"""Dear {client_name},

Thank you for choosing Your Business. Below are the details of your invoice:

Invoice Number: {invoice_id}
Project: {project_name or 'Not specified'}
Amount Due: ${amount:.2f}
Due Date: {due_date}
Description: {description}

Payment Method: {payment_method or 'Please contact us for payment options'}
Notes: {notes or 'None'}

Please ensure payment is made by the due date. For inquiries, contact us at {SMTP_USER}.

Best regards,
Your Business Team
{SMTP_USER}
[Insert Your Business Address]
"""
    send_email(client_email, subject, body)
    mark_invoice_sent(invoice_id)

def send_bulk_invoice_emails(invoice_ids):
    invoices = list_invoices()
    target_invoices = [inv for inv in invoices if inv[0] in invoice_ids]

    success_count = 0
    failed_count = 0

    for inv in target_invoices:
        inv_id, client_name, client_email, amount, desc, created_at, sent, due_date, payment_method, project_name, notes = inv

        if sent:
            print(f"Invoice #{inv_id} already sent, skipping...")
            continue

        try:
            send_invoice_email(inv_id, client_email, client_name, amount, desc, due_date, payment_method, project_name, notes)
            success_count += 1
        except Exception as e:
            print(f"Failed to send invoice #{inv_id}: {e}")
            failed_count += 1

    return success_count, failed_count

def send_bulk_client_emails(client_emails, subject, message):
    success_count = 0
    failed_count = 0

    for email in client_emails:
        try:
            send_email(email, subject, message)
            success_count += 1
        except Exception as e:
            print(f"Failed to send to {email}: {e}")
            failed_count += 1

    return success_count, failed_count

def daily_summary_job():
    invoices = list_invoices()
    today = datetime.date.today().isoformat()
    recent = [inv for inv in invoices if inv[5].startswith(today)]
    if not recent:
        print("No invoices today; skipping summary.")
        return
    body_lines = [
        "Your Business - Daily Invoice Summary",
        f"Date: {datetime.datetime.now().strftime('%B %d, %Y')}",
        "",
        "Summary of Invoices Created Today:"
    ]
    for inv in recent:
        inv_id, client_name, client_email, amount, desc, created_at, sent, due_date, payment_method, project_name, _ = inv
        sent_status = "Sent" if sent else "Not Sent"
        body_lines.append(f"- Invoice #{inv_id} | Client: {client_name} | Amount: ${amount:.2f} | Project: {project_name or 'N/A'} | Status: {sent_status}")
    body_lines.extend([
        "",
        "For any questions, please contact the administration team at {SMTP_USER}.",
        "",
        "Best regards,",
        "Your Business Team"
    ])
    body = "\n".join(body_lines)
    send_email(SMTP_USER, f"Daily Invoice Summary - {today}", body)

def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(daily_summary_job, 'cron', hour=DAILY_SUMMARY_HOUR, minute=0)
    scheduler.start()

class BulkInvoiceEmailDialog:
    def __init__(self, parent):
        self.parent = parent
        self.selected_invoices = []
        
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("📧 Bulk Invoice Emails")
        self.dialog.geometry("700x500")
        self.dialog.resizable(True, True)
        self.dialog.transient(parent)
        self.dialog.grab_set()
        
        # Center the dialog
        self.dialog.geometry(f"+{parent.winfo_rootx()+50}+{parent.winfo_rooty()+50}")
        
        self.create_widgets()
        self.load_unsent_invoices()
        
    def create_widgets(self):
        # Title
        title_frame = ttk.Frame(self.dialog)
        title_frame.pack(fill='x', padx=10, pady=10)
        
        ttk.Label(title_frame, text="Bulk Invoice Email Sender", 
                 font=('Segoe UI', 12, 'bold')).pack(pady=5)
        
        ttk.Label(title_frame, text="Select unsent invoices to send emails in bulk", 
                 font=('Segoe UI', 9)).pack()
        
        # Controls frame
        controls_frame = ttk.Frame(self.dialog)
        controls_frame.pack(fill='x', padx=10, pady=5)
        
        ttk.Button(controls_frame, text="Select All", 
                  command=self.select_all).pack(side='left', padx=5)
        ttk.Button(controls_frame, text="Deselect All", 
                  command=self.deselect_all).pack(side='left', padx=5)
        ttk.Button(controls_frame, text="Refresh List", 
                  command=self.load_unsent_invoices).pack(side='left', padx=5)
        
        # List frame
        list_frame = ttk.Frame(self.dialog)
        list_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Treeview for invoices
        columns = ('Select', 'ID', 'Client', 'Amount', 'Project', 'Due Date')
        self.invoices_tree = ttk.Treeview(list_frame, columns=columns, show='tree headings', height=12)
        
        # Define headings
        self.invoices_tree.heading('Select', text='✓')
        self.invoices_tree.heading('ID', text='ID')
        self.invoices_tree.heading('Client', text='Client')
        self.invoices_tree.heading('Amount', text='Amount')
        self.invoices_tree.heading('Project', text='Project')
        self.invoices_tree.heading('Due Date', text='Due Date')
        
        # Set column widths
        self.invoices_tree.column('Select', width=40)
        self.invoices_tree.column('ID', width=60)
        self.invoices_tree.column('Client', width=150)
        self.invoices_tree.column('Amount', width=80)
        self.invoices_tree.column('Project', width=150)
        self.invoices_tree.column('Due Date', width=100)
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(list_frame, orient='vertical', command=self.invoices_tree.yview)
        self.invoices_tree.configure(yscrollcommand=scrollbar.set)
        
        self.invoices_tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        
        # Bind click event for selection
        self.invoices_tree.bind('<Button-1>', self.on_tree_click)
        
        # Stats frame
        stats_frame = ttk.Frame(self.dialog)
        stats_frame.pack(fill='x', padx=10, pady=5)
        
        self.stats_label = ttk.Label(stats_frame, text="Selected: 0 invoices")
        self.stats_label.pack(side='left')
        
        # Button frame
        button_frame = ttk.Frame(self.dialog)
        button_frame.pack(fill='x', padx=10, pady=10)
        
        ttk.Button(button_frame, text="Send Selected Emails", 
                  command=self.send_emails, style='Action.TButton').pack(side='left', padx=5)
        ttk.Button(button_frame, text="Cancel", 
                  command=self.dialog.destroy).pack(side='left', padx=5)
        
        self.progress = ttk.Progressbar(button_frame, mode='indeterminate')
        
    def load_unsent_invoices(self):
        # Clear existing items
        for item in self.invoices_tree.get_children():
            self.invoices_tree.delete(item)
            
        # Load unsent invoices
        invoices = get_unsent_invoices()
        self.all_invoices = {inv[0]: inv for inv in invoices}  # Store by ID
        
        for inv in invoices:
            inv_id, client_name, client_email, amount, desc, due_date, payment_method, project_name, notes = inv
            status = "☐"  # Unchecked
            self.invoices_tree.insert('', 'end', iid=str(inv_id), values=(
                status, inv_id, client_name, f"${amount:.2f}", 
                project_name or 'N/A', due_date or 'N/A'
            ))
        
        self.update_stats()
    
    def on_tree_click(self, event):
        item = self.invoices_tree.identify_row(event.y)
        column = self.invoices_tree.identify_column(event.x)
        
        if item and column == '#1':  # Clicked on selection column
            inv_id = int(item)
            current_status = self.invoices_tree.set(item, 'Select')
            
            if current_status == "☐":
                self.invoices_tree.set(item, 'Select', "✓")
                if inv_id not in self.selected_invoices:
                    self.selected_invoices.append(inv_id)
            else:
                self.invoices_tree.set(item, 'Select', "☐")
                if inv_id in self.selected_invoices:
                    self.selected_invoices.remove(inv_id)
            
            self.update_stats()
    
    def select_all(self):
        for item in self.invoices_tree.get_children():
            inv_id = int(item)
            self.invoices_tree.set(item, 'Select', "✓")
            if inv_id not in self.selected_invoices:
                self.selected_invoices.append(inv_id)
        self.update_stats()
    
    def deselect_all(self):
        for item in self.invoices_tree.get_children():
            self.invoices_tree.set(item, 'Select', "☐")
        self.selected_invoices.clear()
        self.update_stats()
    
    def update_stats(self):
        total = len(self.invoices_tree.get_children())
        selected = len(self.selected_invoices)
        self.stats_label.config(text=f"Selected: {selected} of {total} invoices")
    
    def send_emails(self):
        if not self.selected_invoices:
            messagebox.showwarning("No Selection", "Please select at least one invoice to send.")
            return
            
        confirm = messagebox.askyesno(
            "Confirm Bulk Send", 
            f"Send emails for {len(self.selected_invoices)} invoices?\n\n"
            "This may take a few minutes depending on the number of emails."
        )
        
        if not confirm:
            return
        
        # Show progress
        self.progress.pack(side='left', padx=10)
        self.progress.start()
        
        # Disable send button during process
        for widget in self.dialog.winfo_children():
            if isinstance(widget, ttk.Frame):
                for child in widget.winfo_children():
                    if isinstance(child, ttk.Button) and "Send" in child.cget('text'):
                        child.config(state='disabled')
        
        # Send in background thread
        def send_thread():
            success, failed = send_bulk_invoice_emails(self.selected_invoices)
            
            # Update UI in main thread
            self.dialog.after(0, lambda: self.send_complete(success, failed))
        
        threading.Thread(target=send_thread, daemon=True).start()
    
    def send_complete(self, success, failed):
        self.progress.stop()
        self.progress.pack_forget()
        
        # Re-enable send button
        for widget in self.dialog.winfo_children():
            if isinstance(widget, ttk.Frame):
                for child in widget.winfo_children():
                    if isinstance(child, ttk.Button) and "Send" in child.cget('text'):
                        child.config(state='normal')
        
        messagebox.showinfo(
            "Bulk Send Complete",
            f"Emails sent successfully: {success}\n"
            f"Failed: {failed}\n\n"
            "The invoice list will be refreshed."
        )
        
        # Refresh the main app's invoice list
        app = self.parent.winfo_children()[0]  # Get App instance
        if hasattr(app, 'refresh_invoices'):
            app.refresh_invoices()
        
        self.dialog.destroy()


class BulkClientEmailDialog:
    def __init__(self, parent):
        self.parent = parent
        self.selected_clients = set()
        
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("📧 Bulk Client Emails")
        self.dialog.geometry("600x500")
        self.dialog.resizable(True, True)
        self.dialog.transient(parent)
        self.dialog.grab_set()
        
        self.create_widgets()
        self.load_clients()
        
    def create_widgets(self):
        # Title
        title_frame = ttk.Frame(self.dialog)
        title_frame.pack(fill='x', padx=10, pady=10)
        
        ttk.Label(title_frame, text="Bulk Client Email", 
                 font=('Segoe UI', 12, 'bold')).pack()
        
        # Client selection
        client_frame = ttk.LabelFrame(self.dialog, text="Select Clients")
        client_frame.pack(fill='both', expand=True, padx=10, pady=5)
        
        # Client list with checkboxes
        self.client_listbox = tk.Listbox(client_frame, selectmode='multiple', font=('Consolas', 9))
        scrollbar = ttk.Scrollbar(client_frame, orient='vertical', command=self.client_listbox.yview)
        self.client_listbox.configure(yscrollcommand=scrollbar.set)
        
        self.client_listbox.pack(side='left', fill='both', expand=True, padx=5, pady=5)
        scrollbar.pack(side='right', fill='y', pady=5)
        
        # Email content
        content_frame = ttk.LabelFrame(self.dialog, text="Email Content")
        content_frame.pack(fill='x', padx=10, pady=5)
        
        ttk.Label(content_frame, text="Subject:").grid(row=0, column=0, sticky='w', padx=5, pady=2)
        self.subject_entry = ttk.Entry(content_frame, width=50)
        self.subject_entry.grid(row=0, column=1, sticky='we', padx=5, pady=2)
        
        ttk.Label(content_frame, text="Message:").grid(row=1, column=0, sticky='nw', padx=5, pady=2)
        self.message_text = tk.Text(content_frame, width=50, height=8)
        self.message_text.grid(row=1, column=1, sticky='we', padx=5, pady=2)
        
        # Button frame
        button_frame = ttk.Frame(self.dialog)
        button_frame.pack(fill='x', padx=10, pady=10)
        
        ttk.Button(button_frame, text="Send to Selected Clients", 
                  command=self.send_emails).pack(side='left', padx=5)
        ttk.Button(button_frame, text="Cancel", 
                  command=self.dialog.destroy).pack(side='left', padx=5)
    
    def load_clients(self):
        clients = get_all_clients_with_invoices()
        for client in clients:
            client_id, name, email, phone = client
            self.client_listbox.insert(tk.END, f"{name} | {email} | {phone}")
    
    def send_emails(self):
        selected_indices = self.client_listbox.curselection()
        if not selected_indices:
            messagebox.showwarning("No Selection", "Please select at least one client.")
            return
            
        subject = self.subject_entry.get().strip()
        message = self.message_text.get("1.0", tk.END).strip()
        
        if not subject or not message:
            messagebox.showwarning("Missing Content", "Please enter both subject and message.")
            return
        
        # Get selected client emails
        clients = get_all_clients_with_invoices()
        selected_emails = [clients[i][2] for i in selected_indices]
        
        confirm = messagebox.askyesno(
            "Confirm Send", 
            f"Send email to {len(selected_emails)} clients?\n\nSubject: {subject}"
        )
        
        if confirm:
            success, failed = send_bulk_client_emails(selected_emails, subject, message)
            messagebox.showinfo(
                "Send Complete",
                f"Emails sent successfully: {success}\nFailed: {failed}"
            )
            self.dialog.destroy()
# ----------------------------------------

class App:
    def __init__(self, root):
        self.root = root
        root.title("Business Manager")
        root.geometry("800x600")

        self.style = ttk.Style()
        self.style.theme_use('clam')

        self.style.configure('Title.TLabel', font=('Segoe UI', 12, 'bold'))
        self.style.configure('Action.TButton', font=('Segoe UI', 9))
        self.style.configure('Listbox.TFrame', relief='solid', borderwidth=1)

        init_db()

        start_scheduler()

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)

        self.clients_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.clients_frame, text='Clients')
        self.setup_clients_tab()

        self.invoices_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.invoices_frame, text='Invoices')
        self.setup_invoices_tab()

        self.ai_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.ai_frame, text='AI Insights')
        self.setup_ai_tab()

    def setup_clients_tab(self):
        controls_frame = ttk.Frame(self.clients_frame)
        controls_frame.pack(fill='x', padx=5, pady=5)

        ttk.Label(controls_frame, text="Search:").pack(side='left', padx=(0, 5))
        self.client_search_var = tk.StringVar()
        self.client_search_entry = ttk.Entry(controls_frame, textvariable=self.client_search_var, width=20)
        self.client_search_entry.pack(side='left', padx=5)
        self.client_search_var.trace("w", self.search_clients)

        ttk.Button(controls_frame, text="Add Client", command=self.add_client_ui, style='Action.TButton').pack(side='left', padx=5)
        ttk.Button(controls_frame, text="Refresh", command=self.refresh_clients, style='Action.TButton').pack(side='left', padx=5)

        list_frame = ttk.Frame(self.clients_frame, style='Listbox.TFrame')
        list_frame.pack(fill='both', expand=True, padx=5, pady=5)

        self.clients_listbox = tk.Listbox(list_frame, font=('Consolas', 9))
        scrollbar = ttk.Scrollbar(list_frame, orient='vertical', command=self.clients_listbox.yview)
        self.clients_listbox.configure(yscrollcommand=scrollbar.set)

        self.clients_listbox.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        self.refresh_clients()

    def setup_invoices_tab(self):
        controls_frame = ttk.Frame(self.invoices_frame)
        controls_frame.pack(fill='x', padx=5, pady=5)

        ttk.Button(controls_frame, text="Create Invoice", command=self.create_invoice_ui, style='Action.TButton').pack(side='left', padx=5)
        ttk.Button(controls_frame, text="Send Selected", command=self.send_selected_invoice, style='Action.TButton').pack(side='left', padx=5)

        ttk.Button(controls_frame, text="📧 Bulk Email", command=self.bulk_email_ui, style='Action.TButton').pack(side='left', padx=5)

        ttk.Button(controls_frame, text="Refresh", command=self.refresh_invoices, style='Action.TButton').pack(side='left', padx=5)

        list_frame = ttk.Frame(self.invoices_frame, style='Listbox.TFrame')
        list_frame.pack(fill='both', expand=True, padx=5, pady=5)

        columns = ('ID', 'Client', 'Amount', 'Project', 'Status', 'Due Date')
        self.invoices_tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=15)

        self.invoices_tree.heading('ID', text='ID')
        self.invoices_tree.heading('Client', text='Client')
        self.invoices_tree.heading('Amount', text='Amount')
        self.invoices_tree.heading('Project', text='Project')
        self.invoices_tree.heading('Status', text='Status')
        self.invoices_tree.heading('Due Date', text='Due Date')

        self.invoices_tree.column('ID', width=50)
        self.invoices_tree.column('Client', width=150)
        self.invoices_tree.column('Amount', width=80)
        self.invoices_tree.column('Project', width=150)
        self.invoices_tree.column('Status', width=80)
        self.invoices_tree.column('Due Date', width=100)

        scrollbar = ttk.Scrollbar(list_frame, orient='vertical', command=self.invoices_tree.yview)
        self.invoices_tree.configure(yscrollcommand=scrollbar.set)

        self.invoices_tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        self.refresh_invoices()

    def setup_ai_tab(self):
        main_frame = ttk.Frame(self.ai_frame)
        main_frame.pack(fill='both', expand=True, padx=10, pady=10)

        title_label = ttk.Label(main_frame, text="AI Business Assistant",
                               font=('Segoe UI', 14, 'bold'))
        title_label.pack(pady=10)

        features_frame = ttk.LabelFrame(main_frame, text="AI Features")
        features_frame.pack(fill='x', pady=10)

        ttk.Button(features_frame, text="📊 Get Business Insights",
                  command=self.generate_business_insights, width=25).pack(pady=5)

        ttk.Button(features_frame, text="✉️ Generate Payment Reminder",
                  command=self.generate_payment_reminder, width=25).pack(pady=5)

        ttk.Button(features_frame, text="💡 Smart Recommendations",
                  command=self.generate_smart_recommendations, width=25).pack(pady=5)

        results_frame = ttk.LabelFrame(main_frame, text="AI Results")
        results_frame.pack(fill='both', expand=True, pady=10)

        self.ai_results_text = scrolledtext.ScrolledText(results_frame, height=15, wrap='word')
        self.ai_results_text.pack(fill='both', expand=True, padx=5, pady=5)

        self.ai_status = ttk.Label(main_frame, text="Ready to generate AI insights",
                                  font=('Segoe UI', 8), foreground='green')
        self.ai_status.pack(pady=5)

    def generate_business_insights(self):
        invoices = list_invoices()
        if not invoices:
            messagebox.showinfo("No Data", "Pehle kuch invoices create karo")
            return

        invoices_data = f"Total Invoices: {len(invoices)}\n\n"
        total_revenue = 0
        clients = {}

        for inv in invoices[:20]:
            inv_id, client_name, client_email, amount, desc, created_at, sent, due_date, payment_method, project_name, notes = inv
            total_revenue += amount
            clients[client_name] = clients.get(client_name, 0) + amount

            invoices_data += f"Invoice #{inv_id}: {client_name} - ${amount} - {project_name}\n"

        invoices_data += f"\nTotal Revenue: ${total_revenue:.2f}\n"
        invoices_data += f"Unique Clients: {len(clients)}\n"

        top_clients = sorted(clients.items(), key=lambda x: x[1], reverse=True)[:5]
        invoices_data += "Top 5 Clients:\n"
        for client, amt in top_clients:
            invoices_data += f"- {client}: ${amt:.2f}\n"

        self.ai_status.config(text="🤖 AI analyzing business data...")
        self.ai_results_text.delete('1.0', tk.END)
        self.ai_results_text.insert('1.0', "Analyzing your business data...\n\n")

        def analyze_data():
            insights = generate_business_insights_ai(invoices_data)
            self.ai_frame.after(0, lambda: self.display_ai_results(insights, "Business Insights"))

        threading.Thread(target=analyze_data, daemon=True).start()

    def generate_payment_reminder(self):
        clients = list_clients()
        if not clients:
            messagebox.showinfo("No Clients", "Pehle kuch clients add karo")
            return

        client_dialog = ClientSelectionDialog(self.root, "Select Client for Payment Reminder")
        if not client_dialog.result:
            return

        client_id, client_name = client_dialog.result

        conn = sqlite3.connect(DB)
        cur = conn.cursor()
        cur.execute("""SELECT id, amount, due_date FROM invoices
                      WHERE client_id = ? AND sent = 1""", (client_id,))
        pending_invoices = cur.fetchall()
        conn.close()

        if not pending_invoices:
            messagebox.showinfo("No Pending Invoices", "Is client ke sab invoices already paid hain")
            return

        inv_id, amount, due_date = pending_invoices[0]

        self.ai_status.config(text="🤖 AI generating payment reminder...")
        self.ai_results_text.delete('1.0', tk.END)
        self.ai_results_text.insert('1.0', "Creating payment reminder...\n\n")

        def generate_reminder():
            reminder = generate_payment_reminder_ai(client_name, inv_id, amount)
            self.ai_frame.after(0, lambda: self.display_ai_results(reminder, f"Payment Reminder for {client_name}"))

        threading.Thread(target=generate_reminder, daemon=True).start()

    def generate_smart_recommendations(self):
        invoices = list_invoices()
        if len(invoices) < 5:
            messagebox.showinfo("More Data Needed", "Kam se kam 5 invoices hone chahiye recommendations ke liye")
            return

        self.ai_status.config(text="🤖 AI generating recommendations...")
        self.ai_results_text.delete('1.0', tk.END)
        self.ai_results_text.insert('1.0', "Generating smart recommendations...\n\n")

        def generate_recommendations():
            recent_invoices = invoices[:10]
            data_summary = "Recent Invoices:\n"
            for inv in recent_invoices:
                inv_id, client_name, client_email, amount, desc, created_at, sent, due_date, payment_method, project_name, notes = inv
                data_summary += f"- {client_name}: ${amount} for {project_name}\n"

            recommendations = get_groq_ai_response(f"""Analyze this business data and provide growth recommendations:
{data_summary}

Provide 3 actionable business growth recommendations. Be specific and practical.""")

            self.ai_frame.after(0, lambda: self.display_ai_results(recommendations, "Business Recommendations"))

        threading.Thread(target=generate_recommendations, daemon=True).start()

    def display_ai_results(self, results, title):
        self.ai_results_text.delete('1.0', tk.END)
        self.ai_results_text.insert('1.0', f"=== {title} ===\n\n")
        self.ai_results_text.insert('end', results)
        self.ai_status.config(text="✅ AI analysis complete!")

    def bulk_email_ui(self):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Send Multiple Invoices", command=self.bulk_invoice_emails)
        menu.add_command(label="Email Multiple Clients", command=self.bulk_client_emails)

        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            menu.grab_release()

    def bulk_invoice_emails(self):
        BulkInvoiceEmailDialog(self.root)

    def bulk_client_emails(self):
        BulkClientEmailDialog(self.root)

    def add_client_ui(self):
        dialog = ClientDialog(self.root, "Add Client")
        if dialog.result:
            name, email, phone = dialog.result
            add_client(name, email, phone)
            messagebox.showinfo("Saved", "Client added.")
            self.refresh_clients()

    def search_clients(self, *args):
        search_term = self.client_search_var.get()
        self.clients_listbox.delete(0, tk.END)
        for c in list_clients(search_term):
            self.clients_listbox.insert(tk.END, f"{c[0]:<4} | {c[1]:<20} | {c[2]:<25} | {c[3]}")

    def refresh_clients(self):
        self.client_search_var.set("")
        self.clients_listbox.delete(0, tk.END)
        for c in list_clients():
            self.clients_listbox.insert(tk.END, f"{c[0]:<4} | {c[1]:<20} | {c[2]:<25} | {c[3]}")

    def create_invoice_ui(self):
        client_dialog = ClientSelectionDialog(self.root, "Select Client for Invoice")
        if not client_dialog.result:
            return

        client_id, client_name = client_dialog.result

        dialog = InvoiceDialog(self.root, f"Create Invoice for {client_name}", client_name)
        if dialog.result:
            amount, desc, due_date, payment_method, project_name, notes = dialog.result

            try:
                add_invoice(client_id, amount, desc, due_date, payment_method or "", project_name or "", notes or "")
                messagebox.showinfo("Saved", f"Invoice created for {client_name}.")
                self.refresh_invoices()
            except sqlite3.Error as e:
                messagebox.showerror("Database Error", f"Failed to create invoice: {e}")

    def refresh_invoices(self):
        for item in self.invoices_tree.get_children():
            self.invoices_tree.delete(item)

        for inv in list_invoices():
            inv_id, client_name, client_email, amount, desc, created_at, sent, due_date, payment_method, project_name, _ = inv
            sent_text = "Sent" if sent else "Pending"
            self.invoices_tree.insert('', 'end', values=(
                inv_id,
                client_name,
                f"${amount:.2f}",
                project_name or 'N/A',
                sent_text,
                due_date or 'N/A'
            ))

    def send_selected_invoice(self):
        sel = self.invoices_tree.selection()
        if not sel:
            messagebox.showwarning("Select Invoice", "Select an invoice to send.")
            return

        item = self.invoices_tree.item(sel[0])
        inv_id = int(item['values'][0])

        invoices = list_invoices()
        target = next((i for i in invoices if i[0] == inv_id), None)
        if not target:
            messagebox.showerror("Error", "Invoice not found.")
            return

        inv_id, client_name, client_email, amount, desc, created_at, sent, due_date, payment_method, project_name, notes = target

        if sent:
            messagebox.showinfo("Already Sent", f"Invoice #{inv_id} has already been sent.")
            return

        if messagebox.askyesno("Send", f"Send invoice {inv_id} to {client_email}?"):
            threading.Thread(target=send_invoice_email,
                           args=(inv_id, client_email, client_name, amount, desc, due_date, payment_method, project_name, notes),
                           daemon=True).start()
            messagebox.showinfo("Sending", "Email sending in background.")
            self.refresh_invoices()


class ClientDialog:
    def __init__(self, parent, title):
        self.result = None
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("400x200")
        self.dialog.resizable(False, False)
        self.dialog.transient(parent)
        self.dialog.geometry(f"+{parent.winfo_rootx()+100}+{parent.winfo_rooty()+100}")

        ttk.Label(self.dialog, text="Client Name:").grid(row=0, column=0, padx=10, pady=10, sticky='e')
        self.name_entry = ttk.Entry(self.dialog, width=30)
        self.name_entry.grid(row=0, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Client Email:").grid(row=1, column=0, padx=10, pady=10, sticky='e')
        self.email_entry = ttk.Entry(self.dialog, width=30)
        self.email_entry.grid(row=1, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Client Phone:").grid(row=2, column=0, padx=10, pady=10, sticky='e')
        self.phone_entry = ttk.Entry(self.dialog, width=30)
        self.phone_entry.grid(row=2, column=1, padx=10, pady=10, sticky='w')

        button_frame = ttk.Frame(self.dialog)
        button_frame.grid(row=3, column=0, columnspan=2, pady=20)

        ttk.Button(button_frame, text="Save", command=self.save).pack(side='left', padx=10)
        ttk.Button(button_frame, text="Cancel", command=self.cancel).pack(side='left', padx=10)

        self.name_entry.focus()
        self.dialog.wait_window()
    
    def save(self):
        name = self.name_entry.get().strip()
        email = self.email_entry.get().strip()
        phone = self.phone_entry.get().strip()
        
        if not name:
            messagebox.showwarning("Invalid Input", "Client name is required.")
            return
            
        self.result = (name, email, phone)
        self.dialog.destroy()
    
    def cancel(self):
        self.dialog.destroy()


class ClientSelectionDialog:
    def __init__(self, parent, title):
        self.result = None
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("600x400")
        self.dialog.resizable(False, False)
        self.dialog.transient(parent)
        self.dialog.geometry(f"+{parent.winfo_rootx()+50}+{parent.winfo_rooty()+50}")

        ttk.Label(self.dialog, text="Select Client for Invoice:", font=('Segoe UI', 10, 'bold')).pack(pady=10)

        search_frame = ttk.Frame(self.dialog)
        search_frame.pack(fill='x', padx=10, pady=5)

        ttk.Label(search_frame, text="Search:").pack(side='left')
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_frame, textvariable=self.search_var, width=30)
        self.search_entry.pack(side='left', padx=5)
        self.search_var.trace("w", self.filter_clients)

        list_frame = ttk.Frame(self.dialog)
        list_frame.pack(fill='both', expand=True, padx=10, pady=10)

        self.clients_listbox = tk.Listbox(list_frame, font=('Consolas', 10), height=15)
        scrollbar = ttk.Scrollbar(list_frame, orient='vertical', command=self.clients_listbox.yview)
        self.clients_listbox.configure(yscrollcommand=scrollbar.set)

        self.clients_listbox.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        self.all_clients = list_clients()
        self.filter_clients()

        button_frame = ttk.Frame(self.dialog)
        button_frame.pack(fill='x', padx=10, pady=10)

        ttk.Button(button_frame, text="Select Client", command=self.select_client).pack(side='left', padx=5)
        ttk.Button(button_frame, text="Cancel", command=self.cancel).pack(side='left', padx=5)

        self.search_entry.focus()
        self.dialog.wait_window()
    
    def filter_clients(self, *args):
        search_term = self.search_var.get().lower()
        self.clients_listbox.delete(0, tk.END)
        
        for client in self.all_clients:
            client_id, name, email, phone = client
            if (search_term in name.lower() or 
                search_term in email.lower() or 
                search_term in str(phone).lower()):
                self.clients_listbox.insert(tk.END, f"{client_id:<4} | {name:<20} | {email:<25} | {phone}")
    
    def select_client(self):
        selection = self.clients_listbox.curselection()
        if not selection:
            messagebox.showwarning("Select Client", "Please select a client from the list.")
            return
            
        client_line = self.clients_listbox.get(selection[0])
        client_id = int(client_line.split("|")[0].strip())
        client_name = client_line.split("|")[1].strip()
        
        self.result = (client_id, client_name)
        self.dialog.destroy()
    
    def cancel(self):
        self.dialog.destroy()


class InvoiceDialog:
    def __init__(self, parent, title, client_name=""):
        self.client_name = client_name
        self.result = None
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("500x450")
        self.dialog.resizable(False, False)
        self.dialog.transient(parent)
        self.dialog.geometry(f"+{parent.winfo_rootx()+50}+{parent.winfo_rooty()+50}")

        ai_frame = ttk.Frame(self.dialog)
        ai_frame.grid(row=0, column=0, columnspan=2, padx=10, pady=10, sticky='ew')

        ttk.Button(ai_frame, text="AI Description Suggestions",
                  command=self.ai_description_suggestions,
                  style='Action.TButton').pack(side='left')

        ttk.Label(ai_frame, text="Project name enter karo aur AI se help lo!",
                 font=('Segoe UI', 8), foreground='blue').pack(side='left', padx=10)

        ttk.Label(self.dialog, text="Amount:").grid(row=1, column=0, padx=10, pady=10, sticky='e')
        self.amount_entry = ttk.Entry(self.dialog, width=30)
        self.amount_entry.grid(row=1, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Description:").grid(row=2, column=0, padx=10, pady=10, sticky='e')
        self.desc_entry = ttk.Entry(self.dialog, width=30)
        self.desc_entry.grid(row=2, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Due Date (YYYY-MM-DD):").grid(row=3, column=0, padx=10, pady=10, sticky='e')
        self.due_date_entry = ttk.Entry(self.dialog, width=30)
        self.due_date_entry.grid(row=3, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Payment Method:").grid(row=4, column=0, padx=10, pady=10, sticky='e')
        self.payment_entry = ttk.Entry(self.dialog, width=30)
        self.payment_entry.grid(row=4, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Project Name:").grid(row=5, column=0, padx=10, pady=10, sticky='e')
        self.project_entry = ttk.Entry(self.dialog, width=30)
        self.project_entry.grid(row=5, column=1, padx=10, pady=10, sticky='w')

        ttk.Label(self.dialog, text="Notes:").grid(row=6, column=0, padx=10, pady=10, sticky='ne')
        self.notes_text = tk.Text(self.dialog, width=30, height=4)
        self.notes_text.grid(row=6, column=1, padx=10, pady=10, sticky='w')

        button_frame = ttk.Frame(self.dialog)
        button_frame.grid(row=7, column=0, columnspan=2, pady=20)

        ttk.Button(button_frame, text="Save", command=self.save).pack(side='left', padx=10)
        ttk.Button(button_frame, text="Cancel", command=self.cancel).pack(side='left', padx=10)

        self.project_entry.focus()
        self.dialog.wait_window()

    def ai_description_suggestions(self):
        project_name = self.project_entry.get().strip()
        amount = self.amount_entry.get().strip()

        if not project_name:
            messagebox.showinfo("AI Suggestion", "Pehle project name enter karo")
            self.project_entry.focus()
            return

        if not amount:
            messagebox.showinfo("AI Suggestion", "Pehle amount enter karo")
            self.amount_entry.focus()
            return

        self.desc_entry.delete(0, tk.END)
        self.desc_entry.insert(0, "🤖 AI generating suggestions...")

        def generate_ai_content():
            suggestions = generate_invoice_description_ai(project_name, amount, self.client_name)
            self.dialog.after(0, lambda: self.show_ai_suggestions(suggestions))

        threading.Thread(target=generate_ai_content, daemon=True).start()

    def show_ai_suggestions(self, suggestions):
        if "Error" in suggestions or "disabled" in suggestions:
            self.desc_entry.delete(0, tk.END)
            self.desc_entry.insert(0, "Manual description enter karo")
            messagebox.showinfo("AI Unavailable",
                              "AI features currently unavailable. Manual description enter karo.")
            return

        suggestion_dialog = tk.Toplevel(self.dialog)
        suggestion_dialog.title("🤖 AI Description Suggestions")
        suggestion_dialog.geometry("600x400")

        ttk.Label(suggestion_dialog, text="Choose a description or create your own:",
                 font=('Segoe UI', 10, 'bold')).pack(pady=10)

        text_frame = ttk.Frame(suggestion_dialog)
        text_frame.pack(fill='both', expand=True, padx=10, pady=5)

        text_widget = scrolledtext.ScrolledText(text_frame, wrap='word', height=12)
        text_widget.pack(fill='both', expand=True)
        text_widget.insert('1.0', suggestions)

        def use_selected_suggestion():
            try:
                selected_text = text_widget.selection_get()
                if selected_text and len(selected_text.strip()) > 10:
                    self.desc_entry.delete(0, tk.END)
                    self.desc_entry.insert(0, selected_text.strip())
                    suggestion_dialog.destroy()
                else:
                    messagebox.showinfo("Selection", "Please select a complete suggestion")
            except:
                messagebox.showinfo("Selection", "Please select text from the suggestions")

        def use_first_suggestion():
            content = text_widget.get('1.0', '1.0 lineend')
            if content and len(content.strip()) > 10:
                self.desc_entry.delete(0, tk.END)
                self.desc_entry.insert(0, content.strip())
                suggestion_dialog.destroy()

        button_frame = ttk.Frame(suggestion_dialog)
        button_frame.pack(fill='x', padx=10, pady=10)

        ttk.Button(button_frame, text="Use Selected Text",
                  command=use_selected_suggestion).pack(side='left', padx=5)
        ttk.Button(button_frame, text="Use First Suggestion",
                  command=use_first_suggestion).pack(side='left', padx=5)
        ttk.Button(button_frame, text="Cancel",
                  command=suggestion_dialog.destroy).pack(side='left', padx=5)

    def save(self):
        amount_str = self.amount_entry.get().strip()
        desc = self.desc_entry.get().strip()
        due_date = self.due_date_entry.get().strip()
        payment_method = self.payment_entry.get().strip()
        project_name = self.project_entry.get().strip()
        notes = self.notes_text.get("1.0", tk.END).strip()

        try:
            amount = float(amount_str)
            if amount <= 0:
                raise ValueError("Amount must be positive")
        except ValueError:
            messagebox.showwarning("Invalid Input", "Amount must be a positive number.")
            return

        if not desc:
            messagebox.showwarning("Invalid Input", "Description is required.")
            return

        if due_date:
            try:
                datetime.datetime.strptime(due_date, "%Y-%m-%d")
            except ValueError:
                messagebox.showwarning("Invalid Input", "Due date must be in YYYY-MM-DD format.")
                return
        else:
            messagebox.showwarning("Invalid Input", "Due date is required.")
            return

        self.result = (amount, desc, due_date, payment_method, project_name, notes)
        self.dialog.destroy()

    def cancel(self):
        self.dialog.destroy()

def start_main_app():
    root = tk.Tk()
    app = App(root)
    root.mainloop()

def admin_login():
    login = tk.Tk()
    login.title("🔐 Business Manager Login")
    login.geometry("400x250")
    login.configure(bg="#121212")
    login.resizable(False, False)
    login.eval('tk::PlaceWindow . center')

    tk.Label(
        login, text="Admin Access Panel",
        font=("Segoe UI", 16, "bold"),
        bg="#121212", fg="#00ff9f"
    ).pack(pady=(25, 10))

    tk.Label(
        login, text="Enter your admin password to continue",
        font=("Segoe UI", 9),
        bg="#121212", fg="#aaa"
    ).pack(pady=(0, 15))

    entry = tk.Entry(
        login, show="•", width=28,
        font=("Consolas", 11),
        bd=0, relief="flat",
        justify="center",
        bg="#1f1f1f", fg="#00ff9f",
        insertbackground="#00ff9f"
    )
    entry.pack(pady=5, ipady=6)
    entry.focus()

    canvas = tk.Canvas(login, width=200, height=1, bg="#00ff9f", highlightthickness=0)
    canvas.pack(pady=(0, 15))

    def on_enter(e): btn.configure(bg="#00ff9f", fg="#000")
    def on_leave(e): btn.configure(bg="#1f1f1f", fg="#00ff9f")

    def check_password():
        if entry.get() == ADMIN_PASSWORD:
            messagebox.showinfo("Access Granted", "Welcome Admin ✅")
            login.destroy()
            start_main_app()
        else:
            messagebox.showerror("Access Denied", "Wrong Password ❌")
            entry.delete(0, tk.END)

    btn = tk.Button(
        login, text="LOGIN",
        command=check_password,
        font=("Segoe UI", 11, "bold"),
        width=14,
        bg="#1f1f1f", fg="#00ff9f",
        relief="flat", cursor="hand2", bd=0
    )
    btn.pack(pady=10)
    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)

    tk.Label(
        login, text="© 2025 Business Manager",
        font=("Segoe UI", 8),
        bg="#121212", fg="#555"
    ).pack(side="bottom", pady=10)

    login.mainloop()

if __name__ == "__main__":
    admin_login()