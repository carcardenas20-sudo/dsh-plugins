// Programa de práctica para aprender a usar el robot sin tocar tu programa de verdad.
// Usuario: demo   Clave: 1234
// Tiene lo que complica la vida real: inicio de sesión, un número que aparece tarde y diálogos que a veces salen.
using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows.Forms;

static class Practica {
  public static string Salida = Environment.GetEnvironmentVariable("PRACTICA_SALIDA") ?? Path.Combine(Path.GetDirectoryName(Application.ExecutablePath), "facturas.csv");

  [STAThread] static void Main() {
    Application.EnableVisualStyles();
    using (var e = new Entrar()) if (e.ShowDialog() != DialogResult.OK) return;
    Application.Run(new Principal());
  }

  public static T Poner<T>(Control padre, T c, string id, string nombre, int x, int y, int w) where T : Control {
    c.Name = id; c.AccessibleName = nombre; c.SetBounds(x, y, w, 26); padre.Controls.Add(c); return c;
  }
  public static void Letrero(Control padre, string t, int x, int y) { padre.Controls.Add(new Label { Text = t, Left = x, Top = y + 4, Width = 90 }); }
}

class Entrar : Form {
  public Entrar() {
    Text = "Entrar a Práctica"; ClientSize = new Size(320, 140); StartPosition = FormStartPosition.CenterScreen; FormBorderStyle = FormBorderStyle.FixedDialog;
    Practica.Letrero(this, "Usuario", 14, 14); var u = Practica.Poner(this, new TextBox(), "txtUsuario", "Usuario", 110, 14, 190);
    Practica.Letrero(this, "Clave", 14, 50); var c = Practica.Poner(this, new TextBox { UseSystemPasswordChar = true }, "txtClave", "Clave", 110, 50, 190);
    var b = Practica.Poner(this, new Button { Text = "Entrar" }, "btnEntrar", "Entrar", 110, 92, 100); b.Height = 30; AcceptButton = b;
    b.Click += delegate {
      if (u.Text == "demo" && c.Text == "1234") DialogResult = DialogResult.OK;
      else MessageBox.Show(this, "Usuario o clave incorrectos", "Entrar a Práctica");
    };
  }
}

class Principal : Form {
  TextBox cliente, valor, nota; ComboBox tipo; CheckBox iva; Label numero; Button guardar; int nuevos = 0;

  public Principal() {
    Text = "Facturación de práctica"; ClientSize = new Size(460, 330); StartPosition = FormStartPosition.CenterScreen;
    var nuevo = Practica.Poner(this, new Button { Text = "Nuevo" }, "btnNuevo", "Nuevo", 14, 12, 90); nuevo.Height = 30;
    Practica.Letrero(this, "Cliente", 14, 56); cliente = Practica.Poner(this, new TextBox(), "txtCliente", "Cliente", 110, 56, 320);
    Practica.Letrero(this, "Valor", 14, 92); valor = Practica.Poner(this, new TextBox(), "txtValor", "Valor", 110, 92, 160);
    Practica.Letrero(this, "Tipo", 14, 128); tipo = Practica.Poner(this, new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList }, "cboTipo", "Tipo", 110, 128, 160);
    tipo.Items.AddRange(new object[] { "Contado", "Crédito", "Regalo" });
    iva = Practica.Poner(this, new CheckBox { Text = "Cobrar IVA" }, "chkIva", "Cobrar IVA", 110, 162, 160);
    Practica.Letrero(this, "Nota", 14, 194); nota = Practica.Poner(this, new TextBox { Multiline = true, AcceptsReturn = true }, "txtNota", "Nota", 110, 194, 320); nota.Height = 60;
    guardar = Practica.Poner(this, new Button { Text = "Guardar" }, "btnGuardar", "Guardar", 110, 272, 100); guardar.Height = 32;
    numero = Practica.Poner(this, new Label { Text = "" }, "lblNumero", null, 230, 280, 200);
    valor.Leave += delegate { long n; if (long.TryParse(valor.Text, out n)) valor.Text = "$ " + n.ToString("N0", new System.Globalization.CultureInfo("es-CO")); };
    nuevo.Click += delegate { Limpiar(); if (++nuevos % 3 == 2) Aviso(); };
    guardar.Click += delegate { Guardar(); };
    Activar(false);
  }

  void Activar(bool si) { cliente.Enabled = valor.Enabled = tipo.Enabled = iva.Enabled = nota.Enabled = guardar.Enabled = si; }
  void Limpiar() { Activar(true); cliente.Text = valor.Text = nota.Text = numero.Text = ""; tipo.SelectedIndex = -1; iva.Checked = false; cliente.Focus(); }

  void Aviso() {   // sale una de cada tres veces
    using (var f = new Form { Text = "Actualización disponible", ClientSize = new Size(330, 110), StartPosition = FormStartPosition.CenterParent, FormBorderStyle = FormBorderStyle.FixedDialog, MinimizeBox = false, MaximizeBox = false }) {
      f.Controls.Add(new Label { Text = "Hay una versión nueva del programa.", Left = 16, Top = 18, Width = 300 });
      var a = new Button { Text = "Actualizar", Left = 90, Top = 62, Width = 100, Height = 30, DialogResult = DialogResult.Yes };
      var b = new Button { Text = "Más tarde", Left = 200, Top = 62, Width = 100, Height = 30, DialogResult = DialogResult.No };
      f.Controls.Add(a); f.Controls.Add(b); f.ShowDialog(this);
    }
  }

  void Guardar() {
    if (cliente.Text.Trim() == "" || valor.Text.Trim() == "" || tipo.SelectedIndex < 0) { MessageBox.Show(this, "Faltan datos", Text); return; }
    var lineas = File.Exists(Practica.Salida) ? File.ReadAllLines(Practica.Salida, Encoding.UTF8) : new string[0];
    foreach (var l in lineas) if (l.Split(';')[1] == cliente.Text) { MessageBox.Show(this, "El cliente " + cliente.Text + " ya existe", Text); return; }
    long n = 0; foreach (var c in valor.Text) if (char.IsDigit(c)) n = n * 10 + (c - '0');
    if (n > 1000000 && MessageBox.Show(this, "La factura " + (1000 + lineas.Length) + " supera el cupo del cliente. ¿Desea continuar?", Text, MessageBoxButtons.YesNo) != DialogResult.Yes) return;
    var num = "FP-" + (1000 + lineas.Length);
    File.AppendAllText(Practica.Salida, string.Join(";", num, cliente.Text, n, tipo.Text, iva.Checked ? "si" : "no", nota.Text.Replace("\r\n", "|")) + "\r\n", new UTF8Encoding(false));
    guardar.Enabled = false;
    var t = new Timer { Interval = 700 }; t.Tick += delegate { t.Stop(); numero.Text = num; }; t.Start();   // como los programas de verdad: responde un momento después
  }
}
