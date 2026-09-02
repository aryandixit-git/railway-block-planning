import { Moon, Sun } from"lucide-react";
import { useEffect, useState } from"react";
import { Button } from"./ui/button";

export function ThemeToggle() {
 const [theme, setTheme] = useState<"light"|"dark">("dark");

 useEffect(() => {
  // Check local storage or default to dark
  const stored = localStorage.getItem("app-theme");
  if (stored ==="light") {
   setTheme("light");
   document.documentElement.classList.remove("dark");
  } else {
   setTheme("dark");
   document.documentElement.classList.add("dark");
  }
 }, []);

 const toggleTheme = () => {
  const newTheme = theme ==="light"?"dark":"light";
  setTheme(newTheme);
  
  if (newTheme ==="dark") {
   document.documentElement.classList.add("dark");
  } else {
   document.documentElement.classList.remove("dark");
  }
  
  try {
   localStorage.setItem("app-theme", newTheme);
  } catch (e) {
   // Ignore
  }
 };

 return (
  <Button
   variant="outline"
   size="icon"
   onClick={toggleTheme}
   className="border-outline-variant text-on-surface-variant hover:text-on-surface hover:bg-surface-variant/50"
   title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
  >
   {theme ==="light"? (
    <Moon className="h-5 w-5"/>
   ) : (
    <Sun className="h-5 w-5"/>
   )}
   <span className="sr-only">Toggle theme</span>
  </Button>
 );
}
