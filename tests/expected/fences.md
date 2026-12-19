

An example, shown not run:

```` markdown
```{python}
print("shown, not run")
```
````

With four backticks and an option line:

```` markdown
```{python}
#| echo: false
x = 1
```
````

A plain block that only mentions chunks:

    {python} is the engine

``` python
print("really run")
```

    really run
