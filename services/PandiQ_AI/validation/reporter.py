"""Validation reporter for generating human-readable reports.
Supports HTML and JSON output formats.
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime

from .runner import ValidationRun

logger = logging.getLogger(__name__)

class ValidationReporter:
    """Generate reports from validation runs."""
    
    def __init__(self, output_dir: str = "reports"):
        """Initialize reporter.
        
        Args:
            output_dir: Directory to save reports.
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
    def generate_json_report(self, run: ValidationRun, filename: str = None) -> str:
        """Generate a JSON report."""
        if not filename:
            filename = f"report_{run.run_id}.json"
            
        filepath = self.output_dir / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(run.to_dict(), f, indent=2)
            
        logger.info(f"JSON report saved to {filepath}")
        return str(filepath)

    def generate_html_report(self, run: ValidationRun, filename: str = None) -> str:
        """Generate an HTML report."""
        if not filename:
            filename = f"report_{run.run_id}.html"
            
        filepath = self.output_dir / filename
        
        metrics = run.metrics
        
        # Helper to format percentages
        def fmt_pct(val):
            return f"{val * 100:.1f}%" if val is not None else "N/A"
            
        # Helper to format floats
        def fmt_float(val):
            return f"{val:.2f}" if val is not None else "N/A"

        # Classification section
        cls_html = ""
        if metrics.classification:
            cls_html = f"""
            <div class="section">
                <h2>Classification Metrics</h2>
                <div class="metrics-grid">
                    <div class="metric-card">
                        <h3>Accuracy</h3>
                        <div class="value">{fmt_pct(metrics.classification.accuracy)}</div>
                    </div>
                    <div class="metric-card">
                        <h3>F1 Score (Macro)</h3>
                        <div class="value">{fmt_pct(metrics.classification.f1_macro)}</div>
                    </div>
                </div>
                
                <h3>Confusion Matrix</h3>
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>True \ Pred</th>
                            {"".join(f"<th>{l}</th>" for l in metrics.classification.labels)}
                        </tr>
                    </thead>
                    <tbody>
                        {"".join(
                            f"<tr><td><b>{true_label}</b></td>" + 
                            "".join(f"<td>{metrics.classification.confusion_matrix[true_label].get(pred_label, 0)}</td>" 
                                    for pred_label in metrics.classification.labels) +
                            "</tr>"
                            for true_label in metrics.classification.labels
                        )}
                    </tbody>
                </table>
            </div>
            """

        # Score section
        score_html = ""
        if metrics.scores:
            score_html = f"""
            <div class="section">
                <h2>Priority Score Metrics</h2>
                <div class="metrics-grid">
                    <div class="metric-card">
                        <h3>MAE</h3>
                        <div class="value">{fmt_float(metrics.scores.mae)}</div>
                    </div>
                    <div class="metric-card">
                        <h3>RMSE</h3>
                        <div class="value">{fmt_float(metrics.scores.rmse)}</div>
                    </div>
                    <div class="metric-card">
                        <h3>Correlation</h3>
                        <div class="value">{fmt_float(metrics.scores.correlation)}</div>
                    </div>
                </div>
            </div>
            """

        # Errors section
        errors_html = ""
        if metrics.high_confidence_errors:
            errors_html = f"""
            <div class="section">
                <h2>High Confidence Errors</h2>
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>True Class</th>
                            <th>Pred Class</th>
                            <th>Confidence</th>
                            <th>Text Preview</th>
                        </tr>
                    </thead>
                    <tbody>
                        {"".join(
                            f"<tr><td>{e['id']}</td><td>{e['true_classification']}</td>"
                            f"<td>{e['pred_classification']}</td><td>{fmt_float(e['confidence'])}</td>"
                            f"<td>{e['text_preview']}</td></tr>"
                            for e in metrics.high_confidence_errors
                        )}
                    </tbody>
                </table>
            </div>
            """

        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>Validation Report - {run.run_id}</title>
            <style>
                body {{ font-family: sans-serif; margin: 2rem; background: #f5f5f5; }}
                .container {{ max-width: 1200px; margin: 0 auto; background: white; padding: 2rem; box-shadow: 0 0 10px rgba(0,0,0,0.1); }}
                .header {{ border-bottom: 2px solid #eee; padding-bottom: 1rem; margin-bottom: 2rem; }}
                .section {{ margin-bottom: 2rem; padding: 1rem; background: #fff; border: 1px solid #eee; }}
                .metrics-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 1rem; }}
                .metric-card {{ background: #f8f9fa; padding: 1rem; text-align: center; border-radius: 4px; }}
                .metric-card h3 {{ margin: 0 0 0.5rem 0; font-size: 0.9rem; color: #666; }}
                .metric-card .value {{ font-size: 1.5rem; font-weight: bold; color: #333; }}
                .data-table {{ width: 100%; border-collapse: collapse; margin-top: 1rem; }}
                .data-table th, .data-table td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
                .data-table th {{ background-color: #f2f2f2; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>Validation Report</h1>
                    <p>Run ID: {run.run_id}</p>
                    <p>Date: {run.timestamp}</p>
                    <p>Model: {run.model_version or 'Unknown'}</p>
                    <p>Samples: {len(run.samples)}</p>
                </div>
                
                {cls_html}
                {score_html}
                {errors_html}
                
            </div>
        </body>
        </html>
        """
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(html_content)
            
        logger.info(f"HTML report saved to {filepath}")
        return str(filepath)
