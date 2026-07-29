import streamlit as st
import json, hashlib, os

# stores all user accounts in a JSON file
# each entry has: password (hashed), restaurant name, and excel file path
USERS_FILE = "users.json"

def load_users():
    # if no accounts exist yet, just return empty
    if not os.path.exists(USERS_FILE):
        return {}
    with open(USERS_FILE, encoding="utf-8") as f:
        return json.load(f)

def save_users(users):
    # write users back to disk after any change
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

def hash_password(pw):
    # never store passwords as plain text, hash them first
    return hashlib.sha256(pw.encode()).hexdigest()

def login(username, password):
    # check if user exists and password matches
    users = load_users()
    if username not in users:
        return False, "Usuario no encontrado."
    if users[username]["password"] != hash_password(password):
        return False, "Contrasena incorrecta."
    return True, users[username]

def register(username, password, restaurant_name):
    # create a new account, reject duplicates and short passwords
    users = load_users()
    if username in users:
        return False, "Ese nombre de usuario ya existe."
    if len(password) < 6:
        return False, "La contrasena debe tener al menos 6 caracteres."
    users[username] = {
        "password": hash_password(password),
        "restaurant_name": restaurant_name,
        "excel_path": None   # gets filled in when they upload their Excel
    }
    save_users(users)
    return True, users[username]

# page config goes first before anything else renders
st.set_page_config(page_title="Asesor de Restaurante", layout="centered")

# if already logged in, show session info and logout button
# session_state keeps the login alive across page interactions
if st.session_state.get("logged_in"):
    st.success(f"Sesion activa: {st.session_state['username']}")
    st.info("Usa el menu de la izquierda para navegar.")
    if st.button("Cerrar sesion"):
        st.session_state.clear()
        st.rerun()
    st.stop()

st.title("Asesor de Restaurante")
st.caption("Sistema de control de costos y margenes")

# two tabs: one to log in, one to register
tab_login, tab_register = st.tabs(["Iniciar sesion", "Crear cuenta"])

with tab_login:
    st.subheader("Iniciar sesion")
    # form so the user can press Enter or click the button without losing field values
    with st.form("login_form"):
        username = st.text_input("Usuario")
        password = st.text_input("Contraseña", type="password")
        submitted = st.form_submit_button("Entrar", use_container_width=True)
    if submitted:
        if not username or not password:
            st.error("Completa todos los campos.")
        else:
            ok, result = login(username, password)
            if ok:
                st.session_state["logged_in"] = True
                st.session_state["username"] = username
                st.session_state["restaurant_name"] = result["restaurant_name"]
                st.session_state["excel_path"] = result.get("excel_path")
                st.rerun()
            else:
                st.error(result)

with tab_register:
    st.subheader("Crear cuenta nueva")
    # wrapping in a form prevents Streamlit from rerunning on every keystroke
    # the user fills everything in and submits once
    with st.form("register_form"):
        new_user       = st.text_input("Usuario")
        new_restaurant = st.text_input("Nombre del restaurante")
        new_pw         = st.text_input("Contraseña", type="password")
        new_pw2        = st.text_input("Confirmar contraseña", type="password")
        submitted = st.form_submit_button("Crear cuenta", use_container_width=True)
    if submitted:
        if not new_user or not new_restaurant or not new_pw or not new_pw2:
            st.error("Completa todos los campos.")
        elif new_pw != new_pw2:
            st.error("Las contraseñas no coinciden.")
        else:
            ok, result = register(new_user, new_pw, new_restaurant)
            if ok:
                st.success("Cuenta creada. Ahora inicia sesion.")
            else:
                st.error(result)